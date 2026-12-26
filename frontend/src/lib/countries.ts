export type Country = {
  iso: string;
  name: string;
  dial: string;
};

/** Код страны + название для пикера в стиле Telegram. */
export const COUNTRIES: Country[] = [
  { iso: 'ru', name: 'Россия', dial: '7' },
  { iso: 'kz', name: 'Казахстан', dial: '7' },
  { iso: 'by', name: 'Беларусь', dial: '375' },
  { iso: 'ua', name: 'Украина', dial: '380' },
  { iso: 'uz', name: 'Узбекистан', dial: '998' },
  { iso: 'kg', name: 'Кыргызстан', dial: '996' },
  { iso: 'tj', name: 'Таджикистан', dial: '992' },
  { iso: 'tm', name: 'Туркменистан', dial: '993' },
  { iso: 'am', name: 'Армения', dial: '374' },
  { iso: 'az', name: 'Азербайджан', dial: '994' },
  { iso: 'ge', name: 'Грузия', dial: '995' },
  { iso: 'md', name: 'Молдова', dial: '373' },
  { iso: 'tr', name: 'Турция', dial: '90' },
  { iso: 'de', name: 'Германия', dial: '49' },
  { iso: 'pl', name: 'Польша', dial: '48' },
  { iso: 'cz', name: 'Чехия', dial: '420' },
  { iso: 'sk', name: 'Словакия', dial: '421' },
  { iso: 'lt', name: 'Литва', dial: '370' },
  { iso: 'lv', name: 'Латвия', dial: '371' },
  { iso: 'ee', name: 'Эстония', dial: '372' },
  { iso: 'fi', name: 'Финляндия', dial: '358' },
  { iso: 'se', name: 'Швеция', dial: '46' },
  { iso: 'no', name: 'Норвегия', dial: '47' },
  { iso: 'gb', name: 'Великобритания', dial: '44' },
  { iso: 'fr', name: 'Франция', dial: '33' },
  { iso: 'es', name: 'Испания', dial: '34' },
  { iso: 'it', name: 'Италия', dial: '39' },
  { iso: 'nl', name: 'Нидерланды', dial: '31' },
  { iso: 'be', name: 'Бельгия', dial: '32' },
  { iso: 'at', name: 'Австрия', dial: '43' },
  { iso: 'ch', name: 'Швейцария', dial: '41' },
  { iso: 'pt', name: 'Португалия', dial: '351' },
  { iso: 'gr', name: 'Греция', dial: '30' },
  { iso: 'ro', name: 'Румыния', dial: '40' },
  { iso: 'bg', name: 'Болгария', dial: '359' },
  { iso: 'hu', name: 'Венгрия', dial: '36' },
  { iso: 'rs', name: 'Сербия', dial: '381' },
  { iso: 'hr', name: 'Хорватия', dial: '385' },
  { iso: 'us', name: 'США', dial: '1' },
  { iso: 'ca', name: 'Канада', dial: '1' },
  { iso: 'il', name: 'Израиль', dial: '972' },
  { iso: 'ae', name: 'ОАЭ', dial: '971' },
  { iso: 'sa', name: 'Саудовская Аравия', dial: '966' },
  { iso: 'eg', name: 'Египет', dial: '20' },
  { iso: 'in', name: 'Индия', dial: '91' },
  { iso: 'cn', name: 'Китай', dial: '86' },
  { iso: 'jp', name: 'Япония', dial: '81' },
  { iso: 'kr', name: 'Южная Корея', dial: '82' },
  { iso: 'th', name: 'Таиланд', dial: '66' },
  { iso: 'vn', name: 'Вьетнам', dial: '84' },
  { iso: 'id', name: 'Индонезия', dial: '62' },
  { iso: 'my', name: 'Малайзия', dial: '60' },
  { iso: 'sg', name: 'Сингапур', dial: '65' },
  { iso: 'ph', name: 'Филиппины', dial: '63' },
  { iso: 'au', name: 'Австралия', dial: '61' },
  { iso: 'nz', name: 'Новая Зеландия', dial: '64' },
  { iso: 'br', name: 'Бразилия', dial: '55' },
  { iso: 'ar', name: 'Аргентина', dial: '54' },
  { iso: 'mx', name: 'Мексика', dial: '52' },
  { iso: 'co', name: 'Колумбия', dial: '57' },
  { iso: 'pe', name: 'Перу', dial: '51' },
  { iso: 'cl', name: 'Чили', dial: '56' },
  { iso: 'ec', name: 'Эквадор', dial: '593' },
  { iso: 've', name: 'Венесуэла', dial: '58' },
  { iso: 'uy', name: 'Уругвай', dial: '598' },
  { iso: 'py', name: 'Парагвай', dial: '595' },
  { iso: 'bo', name: 'Боливия', dial: '591' },
  { iso: 'pa', name: 'Панама', dial: '507' },
  { iso: 'cr', name: 'Коста-Рика', dial: '506' },
  { iso: 'za', name: 'ЮАР', dial: '27' },
  { iso: 'ng', name: 'Нигерия', dial: '234' },
  { iso: 'ke', name: 'Кения', dial: '254' },
];

export function flagUrl(iso: string) {
  return `https://flagcdn.com/h24/${iso}.png`;
}

export function defaultCountry(): Country {
  const lang = (typeof navigator !== 'undefined' ? navigator.language : 'ru').toLowerCase();
  if (lang.startsWith('uk') || lang.includes('-ua')) return COUNTRIES.find((c) => c.iso === 'ua')!;
  if (lang.startsWith('kk') || lang.includes('-kz')) return COUNTRIES.find((c) => c.iso === 'kz')!;
  if (lang.startsWith('be')) return COUNTRIES.find((c) => c.iso === 'by')!;
  return COUNTRIES[0];
}

/** Самая длинная подходящая страна для набора цифр без +. */
export function countryFromDigits(digits: string): Country | undefined {
  const matches = COUNTRIES.filter((c) => digits.startsWith(c.dial)).sort(
    (a, b) => b.dial.length - a.dial.length,
  );
  if (matches[0]?.dial === '7') {
    return COUNTRIES.find((c) => c.iso === 'ru');
  }
  return matches[0];
}

export function formatNational(dial: string, national: string) {
  const d = national.replace(/\D/g, '');
  if (dial === '7') {
    const a = d.slice(0, 3);
    const b = d.slice(3, 6);
    const c = d.slice(6, 8);
    const e = d.slice(8, 10);
    return [a, b, c, e].filter(Boolean).join(' ');
  }
  if (dial === '380') {
    const a = d.slice(0, 2);
    const b = d.slice(2, 5);
    const c = d.slice(5, 7);
    const e = d.slice(7, 9);
    return [a, b, c, e].filter(Boolean).join(' ');
  }
  if (dial === '57') {
    const a = d.slice(0, 3);
    const b = d.slice(3, 6);
    const c = d.slice(6, 10);
    return [a, b, c].filter(Boolean).join(' ');
  }
  const parts: string[] = [];
  for (let i = 0; i < d.length; i += 3) parts.push(d.slice(i, i + 3));
  return parts.join(' ');
}

export function nationalLength(dial: string) {
  if (dial === '7') return 10;
  if (dial === '380' || dial === '375') return 9;
  if (dial === '1') return 10;
  if (dial === '57' || dial === '51' || dial === '56' || dial === '58') return 10;
  return 12;
}
