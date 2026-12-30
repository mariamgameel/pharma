/** The company's currency, for every amount on screen. The till sets it when it learns the company's details. */
export let CUR = "EGP";
export function setCurrency(code?: string) {
  if (code) CUR = code;
}

const COUNTED: Record<string, number[]> = {
  EGP: [200, 100, 50, 20, 10, 5, 1, 0.5, 0.25],
  SAR: [500, 200, 100, 50, 20, 10, 5, 2, 1, 0.5, 0.25, 0.1, 0.05],
  EUR: [200, 100, 50, 20, 10, 5, 2, 1, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01],
};
/** Notes and coins to count when a shift closes. */
export const denominations = (code = CUR) => COUNTED[code] || COUNTED.EGP;
