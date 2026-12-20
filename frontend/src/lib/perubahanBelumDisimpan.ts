// Penanda dari formulir ke kerangka dasbor: pindah menu tidak memuat ulang halaman, jadi beforeunload tidak terpicu.
let ada = false;
export const tandaiPerubahan = (nilai: boolean): void => { ada = nilai; };
export const adaPerubahan = (): boolean => ada;
