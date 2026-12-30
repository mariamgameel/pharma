import { Language } from "../types/pharmacy";

/** Tri-lingual helper supporting Arabic (ar), English (en), and German (de) (NFR-06). */
export function tr(lang: Language, ar: string, en: string, de: string): string {
  if (lang === "ar") return ar;
  if (lang === "de") return de;
  return en;
}
