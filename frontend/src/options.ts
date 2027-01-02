/** Choices for the language, time zone and currency fields. */

// Must match LANGUAGES in config/settings.py.
export const LANGUAGES: [code: string, name: string][] = [
  ["en", "English"],
  ["uk", "Ukrainian"],
  ["de", "German"],
  ["fr", "French"],
  ["es", "Spanish"],
  ["pl", "Polish"],
];

// Browsers still report some zones by old names that the backend rejects.
const RENAMED_ZONES: Record<string, string> = {
  "Africa/Asmera": "Africa/Asmara",
  "America/Buenos_Aires": "America/Argentina/Buenos_Aires",
  "America/Catamarca": "America/Argentina/Catamarca",
  "America/Cordoba": "America/Argentina/Cordoba",
  "America/Godthab": "America/Nuuk",
  "America/Indianapolis": "America/Indiana/Indianapolis",
  "America/Jujuy": "America/Argentina/Jujuy",
  "America/Louisville": "America/Kentucky/Louisville",
  "America/Mendoza": "America/Argentina/Mendoza",
  "Asia/Calcutta": "Asia/Kolkata",
  "Asia/Katmandu": "Asia/Kathmandu",
  "Asia/Rangoon": "Asia/Yangon",
  "Asia/Saigon": "Asia/Ho_Chi_Minh",
  "Atlantic/Faeroe": "Atlantic/Faroe",
  "Europe/Kiev": "Europe/Kyiv",
  "Pacific/Enderbury": "Pacific/Kanton",
  "Pacific/Ponape": "Pacific/Pohnpei",
  "Pacific/Truk": "Pacific/Chuuk",
};

const currentName = (zone: string) => RENAMED_ZONES[zone] ?? zone;

export const TIMEZONES = [
  ...new Set(["UTC", ...Intl.supportedValuesOf("timeZone").map(currentName).sort()]),
];

export function browserTimezone(): string {
  const zone = currentName(Intl.DateTimeFormat().resolvedOptions().timeZone);
  return TIMEZONES.includes(zone) ? zone : "UTC";
}

export function browserLanguage(): string {
  const code = navigator.language.slice(0, 2);
  return LANGUAGES.some(([known]) => known === code) ? code : "en";
}

const currencyNames = new Intl.DisplayNames("en", { type: "currency" });

// ISO 4217. These two must match common/money.py (a backend test checks it).
const CURRENCY_CODES = (
  "AED AFN ALL AMD AOA ARS AUD AWG AZN BAM BBD BDT BHD BIF BMD BND BOB BRL BSD BTN BWP BYN " +
  "BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP " +
  "GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS " +
  "KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR " +
  "MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD " +
  "RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP " +
  "TRY TTD TWD TZS UAH UGX USD UYU UZS VED VES VND VUV WST XAF XCD XCG XOF XPF YER ZAR ZMW " +
  "ZWG"
).split(" ");
export const WITHOUT_CENTS = (
  "BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX VND VUV XAF XOF XPF"
).split(" ");

export const CURRENCIES: [code: string, name: string][] =
  CURRENCY_CODES.map((code) => [code, `${code} – ${currencyNames.of(code)}`]);

/** Adds the current value if the browser does not know it, so saving a form never changes it. */
export const withCurrent = (options: [string, string][], current: string): [string, string][] =>
  options.some(([value]) => value === current) ? options : [[current, current], ...options];

export const TIMEZONE_OPTIONS = TIMEZONES.map((zone): [string, string] => [zone, zone]);

// ISO 3166-1. Must match COUNTRIES in common/validators.py (a backend test checks it).
const COUNTRY_CODES = (
  "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN " +
  "BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ " +
  "DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL " +
  "GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM " +
  "JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME " +
  "MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP " +
  "NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD " +
  "SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO " +
  "TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW"
).split(" ");

const countryNames = new Intl.DisplayNames("en", { type: "region" });

export const countryName = (code: string) => countryNames.of(code) ?? code;

export const COUNTRIES: [code: string, name: string][] = COUNTRY_CODES
  .map((code): [string, string] => [code, countryName(code)])
  .sort((a, b) => a[1].localeCompare(b[1], "en"));
