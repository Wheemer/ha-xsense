const catalogModule = new URL("./migration-localize.js", import.meta.url);
catalogModule.search = new URL(import.meta.url).search;
const {BACKUP_TRANSLATIONS} = await import(catalogModule.href);

export function backupLanguage(hass) {
  const raw = String(hass?.language || hass?.locale?.language || "en").replaceAll("_", "-").toLowerCase();
  const aliases = {nb:"no", "nb-no":"no", "nn":"no", "nn-no":"no", "zh-hans":"zh-CN", "zh-hant":"zh-TW", "zh-sg":"zh-CN", "zh-hk":"zh-TW", "zh-mo":"zh-TW"};
  if (raw.startsWith("zh-hant-")) return "zh-TW";
  if (raw.startsWith("zh-hans-")) return "zh-CN";
  const exact = aliases[raw] || Object.keys(BACKUP_TRANSLATIONS).find(key => key.toLowerCase() === raw);
  if (exact) return exact;
  const base = raw.split("-")[0];
  return base === "zh" ? "zh-CN" : (BACKUP_TRANSLATIONS[base] ? base : "en");
}

export function backupText(hass, source, params = {}) {
  const template = BACKUP_TRANSLATIONS[backupLanguage(hass)]?.[source] || source;
  return template.replace(/\{(\w+)\}/g, (match, name) => {
    const value = params[name];
    if (typeof value === "number") {
      const locale = String(hass?.locale?.language || backupLanguage(hass)).replaceAll("_", "-");
      return new Intl.NumberFormat(locale).format(value);
    }
    return value ?? match;
  });
}

const templates = Object.keys(BACKUP_TRANSLATIONS.en)
  .filter(text => /\{\w+\}/.test(text))
  .sort((left, right) => {
    const weight = (template) =>
      (template.match(/\{\w+\}/g)?.length ?? 0) * 1000 + template.length;
    return weight(right) - weight(left);
  })
  .map(source => {
  const names = [];
  const escaped = source.split(/(\{\w+\})/g).map(part => {
    if (/^\{\w+\}$/.test(part)) { names.push(part.slice(1, -1)); return "([\\s\\S]+?)"; }
    return part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }).join("");
  return {source, names, pattern: new RegExp(`^${escaped}$`)};
});

export function backupMessage(hass, message) {
  if (Object.hasOwn(BACKUP_TRANSLATIONS.en, message)) return backupText(hass, message);
  for (const {source, names, pattern} of templates) {
    const match = message.match(pattern);
    if (!match) continue;
    const params = Object.fromEntries(names.map((name, index) => {
      const value = match[index + 1];
      const description = source === "Missing or ambiguous {value0}" &&
        ["export entity identity", "destination entity identity", "export device ID", "export entity ID"].includes(value);
      return [name, description ? backupText(hass, value) : value];
    }));
    return backupText(hass, source, params);
  }
  // Preserve unrecognized upstream diagnostics rather than hiding their cause.
  return message;
}
