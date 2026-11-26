import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';

const TRANSLATIONS = {
  en: {
    brand: 'KnowFlow AI',
    tagline: 'Knowledge Intelligence Platform',
    dashboard: 'Dashboard',
    documents: 'Documents',
    chat: 'AI Assistant',
    search: 'Search',
    compare: 'Compare Docs',
    knowledge: 'Knowledge & Graph',
    research: 'Research Mode',
    learning: 'Smart Learning',
    notes: 'Notes & KB',
    analytics: 'Analytics & Eval',
    aiModels: 'AI Models',
    workspace: 'Workspace',
    quickUpload: 'Upload Docs',
    searchPlaceholder: 'Search knowledge base...',
    logout: 'Sign Out',
    noData: 'No items yet',
    loading: 'Loading...',
  },
  fa: {
    brand: 'نوفلو هوش مصنوعی',
    tagline: 'پلتفرم هوشمند مدیریت دانش',
    dashboard: 'داشبورد',
    documents: 'اسناد و منابع',
    chat: 'دستیار هوشمند',
    search: 'جستوجوی پیشرفته',
    compare: 'مقایسه اسناد',
    knowledge: 'دانش و گراف',
    research: 'حالت پژوهش',
    learning: 'یادگیری هوشمند',
    notes: 'یادداشت‌ها',
    analytics: 'تحلیل و ارزیابی',
    aiModels: 'مدل‌های هوش مصنوعی',
    workspace: 'فضای کاری',
    quickUpload: 'بارگذاری سند',
    searchPlaceholder: 'جستوجو در دانش...',
    logout: 'خروج',
    noData: 'موردی ثبت نشده است',
    loading: 'در حال بارگذاری...',
  },
};

export const detectTextDir = (text) => {
  if (!text) return 'ltr';
  return /[\u0600-\u06FF]/.test(text) ? 'rtl' : 'ltr';
};

const LanguageContext = createContext(null);

export const LanguageProvider = ({ children }) => {
  const [lang, setLang] = useState(() => localStorage.getItem('kf_lang') || 'en');

  useEffect(() => {
    localStorage.setItem('kf_lang', lang);
    document.documentElement.dir = lang === 'fa' ? 'rtl' : 'ltr';
    document.documentElement.lang = lang;
  }, [lang]);

  const t = useCallback(
    (key, fallback) => TRANSLATIONS[lang]?.[key] || fallback || key,
    [lang]
  );

  const toggleLanguage = () => setLang((prev) => (prev === 'en' ? 'fa' : 'en'));

  return (
    <LanguageContext.Provider value={{ lang, isRTL: lang === 'fa', t, setLang, toggleLanguage }}>
      {children}
    </LanguageContext.Provider>
  );
};

export const useLanguage = () => useContext(LanguageContext);
