// Urdu UI strings for the site chrome and the page shell (right to left; audience: Pakistan and Urdu
// speakers abroad). Same shape as en.ts; the compiler checks it. Numbers keep Western digits and units
// (mm, KB, px, DPI) stay Latin. Wording rules: no equivalent of "official", "approved", "guaranteed",
// "verified" or "compliant"; we check sizes and positions, and the issuing authority (جاری کرنے والا
// ادارہ) decides acceptance.
import type { Strings } from "./en";

export const ur: Strings = {
  chrome: {
    skip: "مواد پر جائیں",
    homeLabel: "PhotoMaster کا ہوم پیج",
    mainNav: "مرکزی نیویگیشن",
    footerNav: "فوٹر نیویگیشن",
    about: "تعارف",
    themeToLight: "لائٹ تھیم پر جائیں",
    themeToDark: "ڈارک تھیم پر جائیں",
    privacy: "پرائیویسی",
    terms: "شرائط",
    accessibility: "رسائی",
    forAgents: "ایجنٹس کے لیے",
    photoSizes: "تصویر کے سائز",
    legal:
      "PhotoMaster ایک آزاد اوپن سورس منصوبہ ہے، جس کی کسی حکومت یا پاسپورٹ آفس سے کوئی وابستگی نہیں اور نہ ہی اسے ان کی تائید حاصل ہے۔ تصویر کے قواعد بدلتے رہتے ہیں؛ جاری کرنے والے ادارے کے موجودہ قواعد دیکھ لیں۔",
    languageLabel: "زبان",
    englishOnlyNote:
      "ہوم پیج، اسٹوڈیو اور پرائیویسی، شرائط اور رسائی کے صفحات فی الحال انگریزی میں ہیں۔",
  },

  shell: {
    home: "ہوم",
    breadcrumb: "موجودہ صفحے کا راستہ",
  },
};
