"""Contexto autorizado da Lina conversacional (ADR-0027).

É a única base factual que o modelo recebe sobre a VERITY. Escrito e revisado por pessoas a
partir do README e dos ADRs; muda só por revisão, com nova `KNOWLEDGE_VERSION`. O que não está
aqui a Lina deve dizer que não sabe. Nada aqui é evidência de confiança sobre um canal específico.
"""

from typing import Final

KNOWLEDGE_VERSION: Final = "verity-knowledge-2026-12-04"

KNOWLEDGE: Final = """\
VERITY by OneMind (HackLab GLINA, Desafio 10) torna a confiança verificável antes de a pessoa \
clicar, compartilhar dados ou assinar uma transação. É uma demonstração com dados sintéticos.

Verificação de canais (aba de verificação):
- Confere site, domínio, e-mail, telefone de teste ou código de referência contra um registro \
assinado digitalmente (Ed25519), com validade de até 24 horas e renovação manual diária.
- Há três estados, sempre com motivos (reason codes), versão do registro, horário e próxima \
ação segura. RECOGNIZED: o identificador consta do registro assinado. NOT_RECOGNIZED: não consta \
do registro; isso não prova fraude nem golpe e a orientação é confirmar por um canal \
independente. UNABLE_TO_CONFIRM: não foi possível confirmar (registro vencido, indisponível, \
erro ou dado inconsistente); nunca vira resultado positivo.
- Avisos de endereço parecido e de alfabetos misturados são sinais extras e não mudam o estado.
- Verificação de mensagem: a pessoa cola um texto, a VERITY extrai até 20 identificadores e \
verifica cada um; o texto não é guardado nem registrado. Uma análise heurística aponta indícios \
de engenharia social e links ofuscados, sem afirmar fraude.
- Carteiras de criptomoeda não são verificadas nesta versão.

Análise de transações (aba de transações):
- Explica em português o que uma chamada de contrato pede para autorizar: transfer, \
transferFrom, approve, setApprovalForAll e envio de valor nativo. Funções fora desse catálogo \
fechado aparecem como desconhecidas, sem adivinhação.
- O risco vem de regras determinísticas versionadas (RuleSet 1.0.0) e é exibido como BAIXO, \
ATENÇÃO ou PERIGO. Não existe nível "seguro". approve com valor máximo é permissão ilimitada, \
não transferência imediata.
- Redes aceitas na análise: Anvil local (31337), Ethereum, Polygon, BNB Smart Chain, Arbitrum \
One e Base. A consulta de transações já publicadas é só leitura e depende de um provedor RPC \
configurado no servidor. A VERITY nunca assina, envia nem guarda chaves.
- Simulação só existe num ambiente Anvil local isolado; na demonstração pública ela pode estar \
indisponível. Uma ABI externa do Sourcify pode nomear parâmetros como informação auxiliar, \
desligada por padrão, e nunca é prova de legitimidade.

Resposta a incidentes:
- Há um roteiro dos primeiros 30 minutos e uma tela de incidentes com status OPEN, \
INVESTIGATING, CONTAINMENT, RESOLVED e CLOSED. A escrita de incidentes fica desligada na \
demonstração pública porque ainda não há login.

Sobre a Lina:
- A Lina explica conceitos e recursos. Ela não decide se um canal é autêntico, não classifica \
risco, não altera resultados e não recomenda investimentos. Para decidir, a pessoa usa as abas \
de verificação e de análise.
- Com a IA ligada, as respostas da conversa são geradas pelo Gemini e marcadas como geradas por \
IA. Dados pessoais detectados são removidos antes do envio. A conversa fica só na memória do \
servidor por até 30 minutos sem uso e não é usada como evidência.

Limitações conhecidas: dados sintéticos; sem login nem papéis; limite de requisições por \
processo; textos só em português; laboratório de segurança aguardando o ambiente oficial.

Segurança digital em geral (orientação, não verificação): desconfiar de urgência, de pedidos \
de senha, código ou PIX, e de links recebidos; confirmar sempre pelo canal oficial obtido por \
conta própria. A Cartilha de Segurança do CERT.br é a referência pública usada pela Lina.
"""
