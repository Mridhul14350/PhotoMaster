// Spanish UI strings for the site chrome and the page shell (neutral Latin American / European mix,
// informal "tú"). Same shape as en.ts; the compiler checks it. Wording rules: no "oficial",
// "aprobado", "garantizado", "verificado" or "conforme"; comprobamos medidas y posiciones y la
// autoridad emisora decide.
import type { Strings } from "./en";

export const es: Strings = {
  chrome: {
    skip: "Saltar al contenido",
    homeLabel: "Inicio de PhotoMaster",
    mainNav: "Navegación principal",
    footerNav: "Navegación del pie de página",
    about: "Acerca de",
    themeToLight: "Cambiar al tema claro",
    themeToDark: "Cambiar al tema oscuro",
    privacy: "Privacidad",
    terms: "Términos",
    accessibility: "Accesibilidad",
    forAgents: "Para agentes",
    photoSizes: "Tamaños de foto",
    legal:
      "PhotoMaster es un proyecto independiente de código abierto, sin afiliación ni respaldo de ningún gobierno ni oficina de pasaportes. Las reglas de las fotos cambian; consulta las reglas vigentes de la autoridad emisora.",
    languageLabel: "Idioma",
    englishOnlyNote:
      "El inicio, el editor y las páginas de privacidad, términos y accesibilidad están en inglés por ahora.",
  },

  shell: {
    home: "Inicio",
    breadcrumb: "Ruta de navegación",
  },
};
