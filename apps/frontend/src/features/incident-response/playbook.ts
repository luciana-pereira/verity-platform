// Roteiro dos primeiros 30 minutos de um incidente (pt-BR). É um checklist de apoio: nada aqui
// envia mensagens, revoga registros, assina ou executa transações. As ações de registro seguem as
// regras de aprovação já definidas (assinatura no Offline Signer, fora desta interface).
export interface PlaybookAction {
  id: string;
  text: string;
}

export interface PlaybookStep {
  id: string;
  startMinute: number;
  endMinute: number;
  title: string;
  owner: string;
  actions: PlaybookAction[];
  /** Evidências a guardar nesta etapa (o que registrar, não dados do incidente). */
  evidence: PlaybookAction[];
  completion: string;
  note?: string;
}

export const PLAYBOOK_MINUTES = 30;

export const PLAYBOOK_NOTICE =
  "Roteiro de apoio: as marcações ficam só neste navegador. Esta tela não envia mensagens, não revoga registros e não executa transações.";

export const PLAYBOOK_STEPS: readonly PlaybookStep[] = [
  {
    id: "m00",
    startMinute: 0,
    endMinute: 5,
    title: "Identificação e contenção inicial",
    owner: "Primeiro respondente",
    actions: [
      { id: "m00-a1", text: "Identificar o que foi observado, por quem e quando." },
      { id: "m00-a2", text: "Registrar o incidente nesta tela (título, descrição, categoria e origem)." },
      { id: "m00-a3", text: "Preservar as evidências originais, sem alterá-las." },
      { id: "m00-a4", text: "Definir a severidade e a prioridade iniciais." },
      { id: "m00-a5", text: "Orientar a contenção: não usar o canal suspeito, não clicar em links e não assinar nada até a confirmação." },
    ],
    evidence: [
      { id: "m00-e1", text: "Textos, capturas e horários originais" },
      { id: "m00-e2", text: "Identificadores envolvidos (URL, domínio, e-mail, telefone, código ou carteira)" },
      { id: "m00-e3", text: "Quem relatou e por qual canal" },
    ],
    completion: "Incidente registrado, evidências preservadas e severidade inicial definida.",
  },
  {
    id: "m05",
    startMinute: 5,
    endMinute: 10,
    title: "Validação e alcance",
    owner: "Líder do incidente",
    actions: [
      { id: "m05-a1", text: "Validar cada indicador na tela de Verificação e nas demais fontes disponíveis." },
      { id: "m05-a2", text: "Estimar o alcance: canais, códigos e pessoas possivelmente afetados." },
      { id: "m05-a3", text: "Coordenar as equipes e definir quem faz o quê." },
      { id: "m05-a4", text: "Escalar internamente conforme a severidade." },
    ],
    evidence: [
      { id: "m05-e1", text: "Resultado de cada verificação (estado e motivos)" },
      { id: "m05-e2", text: "Lista de canais e códigos possivelmente afetados" },
    ],
    completion: "Indicadores validados, alcance estimado e equipes acionadas.",
  },
  {
    id: "m10",
    startMinute: 10,
    endMinute: 15,
    title: "Avaliação de revogação e novo registro",
    owner: "Administrador do registro e responsável criptográfico",
    actions: [
      { id: "m10-a1", text: "Avaliar se algum canal ou código do registro precisa ser revogado." },
      { id: "m10-a2", text: "Preparar a nova versão do registro, com sequência maior que a vigente." },
      { id: "m10-a3", text: "Assinar no Offline Signer, fora desta tela, com a aprovação exigida." },
      { id: "m10-a4", text: "Validar a assinatura e confirmar a sequência antes de publicar." },
    ],
    evidence: [
      { id: "m10-e1", text: "Decisão de revogar ou não, com a justificativa" },
      { id: "m10-e2", text: "Sequência e hash da nova versão do registro" },
    ],
    completion: "Decisão registrada; havendo revogação, novo registro assinado e validado.",
    note: "A revogação segue a dupla aprovação (ou a revogação emergencial, que exige incidente ativo). Esta tela não revoga nem publica registros.",
  },
  {
    id: "m15",
    startMinute: 15,
    endMinute: 20,
    title: "Comunicação ao investidor",
    owner: "Comunicação, atendimento e compliance",
    actions: [
      { id: "m15-a1", text: "Preparar a mensagem ao investidor." },
      { id: "m15-a2", text: "Dizer o que foi confirmado e o que permanece incerto." },
      { id: "m15-a3", text: "Orientar a confirmar por um canal oficial obtido de forma independente." },
      { id: "m15-a4", text: "Revisar o texto com compliance antes de qualquer envio." },
    ],
    evidence: [
      { id: "m15-e1", text: "Texto aprovado da comunicação" },
      { id: "m15-e2", text: "Registro da aprovação de compliance" },
    ],
    completion: "Comunicação aprovada e pronta para envio pelos canais da instituição.",
    note: "A VERITY não envia mensagens: o envio é feito pelos canais da própria instituição.",
  },
  {
    id: "m20",
    startMinute: 20,
    endMinute: 25,
    title: "Monitoramento e reincidência",
    owner: "Segurança e análise",
    actions: [
      { id: "m20-a1", text: "Monitorar novos relatos e indicadores." },
      { id: "m20-a2", text: "Verificar reincidência nos mesmos canais." },
      { id: "m20-a3", text: "Reavaliar a severidade com os novos dados." },
      { id: "m20-a4", text: "Atualizar o status do incidente quando ele mudar." },
    ],
    evidence: [
      { id: "m20-e1", text: "Novos indicadores, com horários" },
      { id: "m20-e2", text: "Severidade reavaliada e o motivo" },
    ],
    completion: "Novos indicadores avaliados e severidade atualizada.",
  },
  {
    id: "m25",
    startMinute: 25,
    endMinute: 30,
    title: "Consolidação e relatório preliminar",
    owner: "Líder do incidente",
    actions: [
      { id: "m25-a1", text: "Consolidar a linha do tempo do incidente." },
      { id: "m25-a2", text: "Registrar as decisões tomadas e quem as tomou." },
      { id: "m25-a3", text: "Listar as pendências, cada uma com um responsável." },
      { id: "m25-a4", text: "Definir o próximo ciclo de investigação." },
      { id: "m25-a5", text: "Redigir o relatório preliminar." },
    ],
    evidence: [
      { id: "m25-e1", text: "Linha do tempo consolidada" },
      { id: "m25-e2", text: "Relatório preliminar" },
    ],
    completion: "Linha do tempo, decisões e pendências consolidadas, com relatório preliminar redigido.",
  },
];
