// Arabic UI strings for the site chrome and the page shell (Modern Standard Arabic, right to left).
// Same shape as en.ts; the compiler checks it. Wording rules: no «رسمي» as a claim of status, no
// «معتمد», «مضمون/ضمان», «موثّق» or «تم التحقق»; "we check sizes and positions" is «نتحقق من المقاسات
// والمواضع» and the issuing authority («الجهة المصدرة») decides.
import type { Strings } from "./en";

export const ar: Strings = {
  chrome: {
    skip: "انتقل إلى المحتوى",
    homeLabel: "الصفحة الرئيسية لـ PhotoMaster",
    mainNav: "التنقل الرئيسي",
    footerNav: "التنقل في التذييل",
    about: "عن المشروع",
    themeToLight: "التبديل إلى المظهر الفاتح",
    themeToDark: "التبديل إلى المظهر الداكن",
    privacy: "الخصوصية",
    terms: "الشروط",
    accessibility: "إمكانية الوصول",
    forAgents: "للوكلاء الآليين",
    photoSizes: "مقاسات الصور",
    legal:
      "PhotoMaster مشروع مستقل مفتوح المصدر، غير تابع لأي حكومة أو مكتب جوازات ولا يحظى بتأييده. تتغير قواعد الصور؛ راجع القواعد الحالية للجهة المصدرة.",
    languageLabel: "اللغة",
    englishOnlyNote:
      "الصفحة الرئيسية والمحرّر وصفحات الخصوصية والشروط وإمكانية الوصول متاحة بالإنجليزية حاليًا.",
  },

  shell: {
    home: "الرئيسية",
    breadcrumb: "مسار التنقل",
  },
};
