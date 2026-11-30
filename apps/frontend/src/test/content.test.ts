import reasonSource from "../../../backend/src/verity/trust/domain/reason_codes.py?raw";
import { REASON_TEXT, STATE_TEXT } from "../content";

test("todo motivo do backend tem explicação em português", () => {
  const reasonBlock = reasonSource.slice(reasonSource.indexOf("class ReasonCode"));
  const codes = [...reasonBlock.matchAll(/^\s+([A-Z_]+) = "([A-Z_]+)"/gm)].map((match) => match[2]!);
  expect(codes.length).toBeGreaterThan(25);
  expect(codes.filter((code) => !(code in REASON_TEXT))).toEqual([]);
});

test("textos de estado não usam vocabulário proibido pelo ADR-0009", () => {
  for (const text of Object.values(STATE_TEXT)) {
    expect(text).not.toMatch(/\b(oficial confirmado|verificado e seguro|fraude|golpe)\b/i);
  }
});
