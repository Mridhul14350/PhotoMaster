// English UI strings for the site chrome and the shell of the static pages. `Strings` is derived from
// this object, so every other language is checked against it by the compiler. The size pages are
// English only; their copy lives in src/ui/pages.
//
// Rules for translators (they apply in every language):
//  - Keep every number, unit and identifier exactly as given.
//  - Never claim more than the tool does: no equivalent of "compliant", "approved", "guaranteed",
//    "verified" or "official". We check sizes and positions; the issuing authority decides.
//  - Translate the independence statement faithfully (chrome.legal).
import { DISCLAIMER } from "../../config";

export const en = {
  // ----------------------------------------------------------- site chrome
  chrome: {
    skip: "Skip to content",
    homeLabel: "PhotoMaster home",
    mainNav: "Main navigation",
    footerNav: "Footer navigation",
    about: "About",
    themeToLight: "Switch to light theme",
    themeToDark: "Switch to dark theme",
    privacy: "Privacy",
    terms: "Terms",
    accessibility: "Accessibility",
    forAgents: "For agents",
    photoSizes: "Photo sizes",
    legal: DISCLAIMER,
    languageLabel: "Language",
    /** Shown in the footer of translated pages; empty in English. */
    englishOnlyNote: "",
  },

  // ------------------------------------------------------------ page shell
  shell: {
    home: "Home",
    breadcrumb: "Breadcrumb",
  },
};

export type Strings = typeof en;
