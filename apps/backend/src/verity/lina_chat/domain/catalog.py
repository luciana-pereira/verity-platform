"""Catálogo fechado de respostas da Lina (pt-BR), com fonte oficial citada para cada tópico.

Fonte: CERT.br, Cartilha de Segurança para Internet (https://cartilha.cert.br/), mantida pelo
Centro de Estudos, Resposta e Tratamento de Incidentes de Segurança no Brasil. O texto abaixo é
uma orientação escrita por nós a partir dos temas públicos da Cartilha, não uma cópia literal
dela; cada resposta aponta para a página oficial correspondente, para quem quiser o texto
completo. Nenhuma referência é inventada: todas as URLs abaixo existem e foram conferidas.
"""

from verity.lina_chat.domain.model import ChatReply, TopicId

CERT_BR_HOME = "https://cartilha.cert.br/"
CERT_BR_FASCICULOS = "https://cartilha.cert.br/fasciculos/"

REPLIES: dict[TopicId, ChatReply] = {
    TopicId.GREETING: ChatReply(
        topic=TopicId.GREETING,
        text=(
            "Oi, eu sou a Lina. Posso explicar como identificar phishing, golpes financeiros, "
            "roubo de identidade, contas comprometidas, vazamento de dados e mensagens "
            "suspeitas. Para conferir um canal específico contra o registro assinado, use a "
            "aba \"O que você deseja verificar?\"; eu não tomo essa decisão aqui no chat."
        ),
        sources=(),
    ),
    TopicId.PHISHING: ChatReply(
        topic=TopicId.PHISHING,
        text=(
            "Phishing é quando alguém tenta fazer você entregar dados (senha, cartão, código "
            "de verificação) se passando por uma instituição, empresa ou pessoa conhecida, "
            "geralmente por e-mail, SMS ou mensagem com um link ou anexo. Sinais comuns: "
            "urgência (\"sua conta será bloqueada\"), erros de português, remetente ou link "
            "que não bate com o oficial, e pedido direto de senha ou código. Antes de clicar "
            "ou responder, confirme pelo canal oficial, obtido por conta própria (não pelo "
            "link ou telefone que vieram na mensagem)."
        ),
        sources=(CERT_BR_HOME, CERT_BR_FASCICULOS),
    ),
    TopicId.FINANCIAL_SCAM: ChatReply(
        topic=TopicId.FINANCIAL_SCAM,
        text=(
            "Golpes financeiros usam urgência e autoridade para fazer você pagar, transferir "
            "ou investir rápido, sem tempo de checar. Exemplos comuns: boleto ou PIX fraudulento, "
            "falso suporte bancário, promessa de rendimento alto e garantido, e cobrança de "
            "taxa antecipada para liberar um prêmio ou empréstimo. Desconfie de pedidos de PIX "
            "ou pagamento antecipado para liberar prêmios, empréstimos ou benefícios. "
            "Antes de pagar, confirme por um canal que você mesmo busque, "
            "não pelo que a mensagem oferece."        
        ),
        sources=(CERT_BR_HOME,),
    ),
    TopicId.IDENTITY_THEFT: ChatReply(
        topic=TopicId.IDENTITY_THEFT,
        text=(
            "Roubo de identidade é quando alguém usa seus dados (CPF, documentos, fotos, "
            "dados bancários) para se passar por você, abrir contas ou fazer compras em seu "
            "nome. Reduza o risco: compartilhe documentos só quando necessário e com quem você "
            "confirmou de forma independente, ative verificação em duas etapas nas contas "
            "importantes e monitore extratos e o CPF em serviços oficiais de consulta. Se "
            "suspeitar que isso já aconteceu, registre boletim de ocorrência e avise os bancos "
            "e serviços envolvidos."
        ),
        sources=(CERT_BR_FASCICULOS,),
    ),
    TopicId.COMPROMISED_ACCOUNT: ChatReply(
        topic=TopicId.COMPROMISED_ACCOUNT,
        text=(
            "Se uma conta sua (e-mail, rede social, banco) está comprometida: troque a senha "
            "imediatamente em um dispositivo que você confia, ative a verificação em duas "
            "etapas, encerre as sessões abertas em outros aparelhos (opção costuma estar nas "
            "configurações de segurança da conta) e confira se e-mail e telefone de "
            "recuperação continuam sendo os seus. Avise contatos próximos: quem invade uma "
            "conta às vezes a usa para pedir dinheiro a conhecidos."
        ),
        sources=(CERT_BR_FASCICULOS,),
    ),
    TopicId.DATA_BREACH: ChatReply(
        topic=TopicId.DATA_BREACH,
        text=(
            "Vazamento de dados é quando informações suas (e-mail, senha, CPF, dados "
            "bancários) saem de algum serviço sem autorização. Depois de um vazamento: troque "
            "a senha do serviço afetado e de qualquer outro lugar que use a mesma senha, ative "
            "a verificação em duas etapas, e redobre a atenção com mensagens que citem dados "
            "reais seus para parecerem legítimas: o fato de saberem seu nome ou CPF não prova "
            "que a mensagem é oficial."
        ),
        sources=(CERT_BR_HOME,),
    ),
    TopicId.SUSPICIOUS_MESSAGE: ChatReply(
        topic=TopicId.SUSPICIOUS_MESSAGE,
        text=(
            "Para uma mensagem que parece suspeita: não clique em links nem abra anexos antes "
            "de confirmar a origem; verifique o link e o remetente aqui na VERITY (abas "
            "\"O que você deseja verificar?\"); e, se pedir pagamento, dado pessoal ou senha, "
            "trate como suspeito até confirmar por um canal que você mesmo busque. "
            "\"Não reconhecido\" no resultado da verificação não significa prova de golpe; "
            "significa que o canal não consta do registro consultado."
        ),
        sources=(CERT_BR_HOME,),
    ),
    TopicId.OUT_OF_SCOPE: ChatReply(
        topic=TopicId.OUT_OF_SCOPE,
        text=(
            "Minhas respostas aqui cobrem phishing, golpes financeiros, roubo de identidade, "
            "contas comprometidas, vazamento de dados e mensagens suspeitas, com base em fontes "
            "oficiais. Para outros assuntos, não tenho uma resposta confiável pronta; não vou "
            "inventar um procedimento. Pergunte sobre um desses temas, ou use as abas de "
            "verificação de canal, mensagem ou transação."
        ),
        sources=(CERT_BR_HOME,),
    ),
    TopicId.AUTHENTICITY_REFUSED: ChatReply(
        topic=TopicId.AUTHENTICITY_REFUSED,
        text=(
            "Eu não decido se um canal é autêntico nem se uma transação é segura: essas "
            "decisões vêm de regras determinísticas, não de mim. Para verificar um canal, "
            "link, e-mail ou mensagem, use a aba \"O que você deseja verificar?\". Para "
            "entender o que uma transação autoriza antes de assinar, use \"Analisar uma "
            "transação\". Aqui no chat eu só explico conceitos gerais de segurança."
        ),
        sources=(),
    ),
}
