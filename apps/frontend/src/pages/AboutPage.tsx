// Tela "Sobre": os textos de "Como funciona" e "Segurança e limites", sem alteração de conteúdo.
export function AboutPage() {
  return (
    <>
      <section className="panel" id="como-funciona" aria-labelledby="how-title">
        <h2 id="how-title">Como funciona</h2>
        <ol className="steps">
          <li><strong>Registro assinado.</strong> A instituição publica a lista dos seus canais oficiais e a assina com Ed25519, numa estação offline.</li>
          <li><strong>Verificação.</strong> A VERITY confere a assinatura, a vigência e a sequência do registro antes de usar qualquer dado.</li>
          <li><strong>Resposta transparente.</strong> Você recebe um de três estados, os motivos e a próxima ação segura. Quando não dá para confirmar, a VERITY diz isso.</li>
        </ol>
      </section>

      <section className="panel" id="seguranca" aria-labelledby="security-title">
        <h2 id="security-title">Segurança e limites</h2>
        <ul>
          <li>“Reconhecido” significa que o canal consta do registro assinado; não garante que a mensagem ou a operação sejam seguras.</li>
          <li>“Não reconhecido” não é acusação de fraude: confirme por um canal oficial obtido por conta própria.</li>
          <li>O texto das mensagens não é armazenado nem registrado.</li>
          <li>Dados da demonstração são sintéticos.</li>
        </ul>
      </section>
    </>
  );
}