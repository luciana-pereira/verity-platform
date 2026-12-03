import {
  RateLimitedError,
  ServiceUnavailableError,
  fetchRegistryStatus,
  verifyIdentifier,
  verifyMessage,
} from "../api";
import { jsonResponse, message, recognized } from "./fixtures";

function mockFetch(...responses: (Response | Error)[]) {
  const fn = vi.fn<typeof fetch>();
  for (const response of responses) {
    if (response instanceof Error) fn.mockRejectedValueOnce(response);
    else fn.mockResolvedValueOnce(response);
  }
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

test("verifyIdentifier envia input_type e value para /api/v1/verifications", async () => {
  const fetchMock = mockFetch(jsonResponse(recognized));
  const result = await verifyIdentifier("DOMAIN", "glina.example");
  expect(result).toEqual(recognized);
  const [url, init] = fetchMock.mock.calls[0]!;
  expect(url).toBe("/api/v1/verifications");
  expect(init?.method).toBe("POST");
  expect(JSON.parse(String(init?.body))).toEqual({ input_type: "DOMAIN", value: "glina.example" });
  expect(init?.credentials).toBe("same-origin");
});

test("verifyMessage envia somente text para /api/v1/verifications/message", async () => {
  const fetchMock = mockFetch(jsonResponse(message));
  await verifyMessage("acesse https://glina.example");
  const [url, init] = fetchMock.mock.calls[0]!;
  expect(url).toBe("/api/v1/verifications/message");
  expect(JSON.parse(String(init?.body))).toEqual({ text: "acesse https://glina.example" });
});

test("falha de rede vira ServiceUnavailableError", async () => {
  mockFetch(new TypeError("network down"));
  await expect(verifyIdentifier("DOMAIN", "x.example")).rejects.toBeInstanceOf(ServiceUnavailableError);
});

test("resposta 422 ou 5xx vira ServiceUnavailableError com o status", async () => {
  mockFetch(jsonResponse({ detail: [] }, 422), jsonResponse({}, 500));
  await expect(verifyIdentifier("DOMAIN", "x")).rejects.toMatchObject({ status: 422 });
  await expect(verifyMessage("x")).rejects.toMatchObject({ status: 500 });
});

test("resposta 429 vira RateLimitedError com a espera informada, sem ser falha do serviço", async () => {
  const limited = (retryAfter?: string) =>
    new Response('{"detail":"Too many requests."}', {
      status: 429,
      headers: retryAfter === undefined ? {} : { "Retry-After": retryAfter },
    });
  mockFetch(limited("17"), limited(), limited("abc"), limited("999999"), limited("0"));
  const first = await verifyIdentifier("DOMAIN", "x").catch((error: unknown) => error);
  expect(first).toBeInstanceOf(RateLimitedError);
  expect(first).not.toBeInstanceOf(ServiceUnavailableError);
  expect(first).toMatchObject({ retryAfterSeconds: 17 });
  // Sem cabeçalho, ilegível, absurdo ou zero: a interface diz apenas "alguns segundos".
  for (const call of [() => verifyMessage("x"), () => verifyIdentifier("DOMAIN", "x"),
    () => verifyMessage("x"), () => verifyMessage("x")]) {
    await expect(call()).rejects.toMatchObject({ name: "RateLimitedError", retryAfterSeconds: null });
  }
});

test("resposta 200 fora do contrato vira ServiceUnavailableError", async () => {
  mockFetch(
    new Response("<html>proxy</html>", { status: 200, headers: { "Content-Type": "text/html" } }),
    jsonResponse({ ...recognized, state: "VERIFIED" }),
    jsonResponse({ items: [{ state: "RECOGNIZED" }], notices: [], next_safe_action: "x" }),
  );
  await expect(verifyIdentifier("DOMAIN", "x")).rejects.toBeInstanceOf(ServiceUnavailableError);
  await expect(verifyIdentifier("DOMAIN", "x")).rejects.toBeInstanceOf(ServiceUnavailableError);
  await expect(verifyMessage("x")).rejects.toBeInstanceOf(ServiceUnavailableError);
});

test("registro: 200 sem payload válido, 503 sem JSON e status inesperado viram ServiceUnavailableError", async () => {
  const valid = { registry_id: "verity-demo", trust_epoch: 1, sequence: 2, issued_at: "x", not_before: "x", expires_at: "2026-12-01T00:00:00Z" };
  mockFetch(
    jsonResponse({ signature: "s", key_id: "k" }),
    jsonResponse({ payload: null }),
    jsonResponse({ payload: { ...valid, expires_at: "não é data" } }),
    jsonResponse({ payload: { ...valid, sequence: "2" } }),
    jsonResponse({ payload: { ...valid, registry_id: undefined } }),
    jsonResponse([]),
    new Response("<html>proxy</html>", { status: 200, headers: { "Content-Type": "text/html" } }),
    new Response("<html>proxy</html>", { status: 503 }),
    jsonResponse({}, 500),
  );
  for (let i = 0; i < 9; i += 1) {
    await expect(fetchRegistryStatus()).rejects.toBeInstanceOf(ServiceUnavailableError);
  }
});

test("registro: 503 ignora motivos que não sejam texto", async () => {
  mockFetch(jsonResponse({ reason_codes: ["REGISTRY_UNAVAILABLE", 7, null] }, 503), jsonResponse({ reason_codes: "x" }, 503));
  await expect(fetchRegistryStatus()).resolves.toEqual({ available: false, reason_codes: ["REGISTRY_UNAVAILABLE"] });
  await expect(fetchRegistryStatus()).resolves.toEqual({ available: false, reason_codes: [] });
});

test("registro: 200 devolve o payload; 503 devolve os motivos", async () => {
  const payload = { registry_id: "verity-demo", trust_epoch: 1, sequence: 2, issued_at: "x", not_before: "x", expires_at: "2026-12-01T00:00:00Z" };
  mockFetch(jsonResponse({ payload, signature: "s", key_id: "k" }), jsonResponse({ reason_codes: ["REGISTRY_UNAVAILABLE"] }, 503));
  await expect(fetchRegistryStatus()).resolves.toEqual({ available: true, payload });
  await expect(fetchRegistryStatus()).resolves.toEqual({ available: false, reason_codes: ["REGISTRY_UNAVAILABLE"] });
});

test("verifyMessage mantém a análise heurística válida e descarta a malformada sem perder a verificação", async () => {
  const valid = {
    rules_version: "r", brands_version: "b", heuristic: true, indicators: [], links: [],
    correlation: "NO_INDICATORS", summary: "Resumo.", limitations: ["L"],
  };
  mockFetch(jsonResponse({ ...message, analysis: valid }));
  expect((await verifyMessage("texto")).analysis).toEqual(valid);
  mockFetch(jsonResponse({ ...message, analysis: { heuristic: true, summary: 1 } }));
  const dropped = await verifyMessage("texto");
  expect(dropped.analysis).toBeUndefined();
  expect(dropped.items).toEqual(message.items);
});