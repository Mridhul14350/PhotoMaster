// Hindi UI strings for the site chrome and the page shell (simple Devanagari as used on Indian
// government and consumer sites; widely used English words such as पासपोर्ट, वीज़ा, KB, px and DPI are
// kept). Same shape as en.ts; the compiler checks it. Wording rules: no equivalent of "compliant",
// "approved", "guaranteed", "verified" or "official" (see BANNED in localize.ts); हम साइज़ और पोज़िशन
// जाँचते हैं, फोटो स्वीकार करना या न करना जारी करने वाला प्राधिकरण तय करता है. Numbers stay in Western digits.
import type { Strings } from "./en";

export const hi: Strings = {
  chrome: {
    skip: "सीधे सामग्री पर जाएँ",
    homeLabel: "PhotoMaster होम",
    mainNav: "मुख्य नेविगेशन",
    footerNav: "फ़ुटर नेविगेशन",
    about: "परिचय",
    themeToLight: "लाइट थीम पर जाएँ",
    themeToDark: "डार्क थीम पर जाएँ",
    privacy: "प्राइवेसी",
    terms: "शर्तें",
    accessibility: "एक्सेसिबिलिटी",
    forAgents: "AI एजेंट के लिए",
    photoSizes: "फ़ोटो के आकार",
    legal:
      "PhotoMaster एक स्वतंत्र ओपन-सोर्स प्रोजेक्ट है, जो किसी भी सरकार या पासपोर्ट कार्यालय से संबद्ध या समर्थित नहीं है। फोटो के नियम बदलते रहते हैं; जारी करने वाले प्राधिकरण के मौजूदा नियम देखें।",
    languageLabel: "भाषा",
    englishOnlyNote:
      "होम, स्टूडियो और प्राइवेसी, शर्तें व एक्सेसिबिलिटी पेज फ़िलहाल अंग्रेज़ी में हैं।",
  },

  shell: {
    home: "होम",
    breadcrumb: "ब्रेडक्रम्ब",
  },
};
