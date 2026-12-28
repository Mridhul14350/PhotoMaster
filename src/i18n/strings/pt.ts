// Portuguese UI strings for the site chrome and the page shell (Brazilian Portuguese that European
// readers understand as well). Same shape as en.ts; the compiler checks it. Wording rules: no
// "oficial", "aprovado", "garantido", "verificado", "homologado" or "conforme"; conferimos medidas e
// posições e a autoridade emissora decide.
import type { Strings } from "./en";

export const pt: Strings = {
  chrome: {
    skip: "Ir para o conteúdo",
    homeLabel: "Página inicial do PhotoMaster",
    mainNav: "Navegação principal",
    footerNav: "Navegação do rodapé",
    about: "Sobre",
    themeToLight: "Mudar para o tema claro",
    themeToDark: "Mudar para o tema escuro",
    privacy: "Privacidade",
    terms: "Termos",
    accessibility: "Acessibilidade",
    forAgents: "Para agentes",
    photoSizes: "Tamanhos de foto",
    legal:
      "O PhotoMaster é um projeto independente de código aberto, sem afiliação nem endosso de nenhum governo ou órgão de passaportes. As regras das fotos mudam; consulte as regras atuais da autoridade emissora.",
    languageLabel: "Idioma",
    englishOnlyNote:
      "A página inicial, o estúdio e as páginas de privacidade, termos e acessibilidade estão em inglês por enquanto.",
  },

  shell: {
    home: "Início",
    breadcrumb: "Trilha de navegação",
  },
};
