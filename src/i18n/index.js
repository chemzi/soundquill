import {getLocale, registerLocale} from './i18n_schema.js';
import zh from './zh_locale.js';

export const chineseLocaleReport = registerLocale('zh', zh);
export const bilingual = (zhText, enText) => getLocale() === 'zh' ? zhText : enText;
export * from './i18n_schema.js';
