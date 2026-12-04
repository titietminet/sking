import { existsSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { equipmentKinds, type Discipline, type EquipmentKind } from "./equipment";

export type Specification = { label: string; value: string; source_url: string };
export type Variant = {
  variant_key: string;
  manufacturer_ref: string | null;
  gtin: string | null;
  size_label: string | null;
  length_cm: number | null;
  brake_width_mm: number | null;
  color: string | null;
  attributes: Record<string, string>;
};
export type Offer = {
  variant_key: string;
  source_url: string;
  seller: string;
  market: string;
  currency: string;
  price_minor: number;
  availability: "in_stock" | "out_of_stock" | "preorder" | "unknown";
  price_kind: "sale" | "list";
  checked_at: string;
};
export type Product = {
  id: number;
  brand: string;
  kind: EquipmentKind;
  discipline?: Discipline;
  manufacturer_ref: string;
  name: string;
  season: string | null;
  published_seasons: string[];
  source_url: string;
  image_url: string | null;
  collected_at: string;
  source_kind: "product_page" | "catalogue_listing";
  retrieved_source_urls: string[];
  specifications: Specification[];
  variants: Variant[];
  offers: Offer[];
  season_evidence: { season: string; source_url: string; evidence: string; checked_at: string }[];
  recommendation: { attributes: Record<string, unknown>; missing: string[] } | null;
};

let products: Product[] | undefined;
let snapshot = "";

export function getProducts(): Product[] {
  const live = process.env.SKING_LIVE_CATALOG;
  const file = live && existsSync(live) ? live : path.join(process.cwd(), "catalog/data/catalog.json");
  const stat = statSync(file);
  const expansion = path.join(process.cwd(), "catalog/data/equipment.json");
  const version = `${file}:${stat.ino}:${stat.mtimeMs}:${statSync(expansion).mtimeMs}`;
  if (!products || snapshot !== version) {
    const catalogue = (JSON.parse(readFileSync(file, "utf8")) as { products: Product[] }).products;
    const equipment = JSON.parse(readFileSync(expansion, "utf8")) as { products: Product[]; reviews: Record<string, Partial<Product>> };
    const byId = new Map(catalogue.map((product) => [product.id, product]));
    for (const product of equipment.products) {
      byId.set(product.id, { ...product, offers: byId.get(product.id)?.offers ?? product.offers });
    }
    products = [...byId.values()].map((product) => ({ ...product, ...equipment.reviews[`${product.brand}:${product.manufacturer_ref}`] }));
    snapshot = version;
  }
  return products;
}

export function availableOffers(product: Product): Offer[] {
  const oldest = Date.now() - 7 * 86400_000;
  return (product.offers ?? []).filter((offer) => offer.price_kind === "sale" && offer.availability === "in_stock"
    && offer.currency === "EUR" && ["FR", "EU"].includes(offer.market) && offer.price_minor > 0
    && Date.parse(offer.checked_at) >= oldest && Date.parse(offer.checked_at) <= Date.now() + 60_000)
    .sort((a, b) => a.price_minor - b.price_minor);
}

export function priceLabel(product: Product): string {
  const offer = availableOffers(product)[0];
  return offer ? new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" }).format(offer.price_minor / 100) : "Prix à vérifier";
}

export function normalize(value: string): string {
  return value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

export function productDiscipline(product: Product): Discipline {
  if (product.discipline) return product.discipline;
  const category = product.specifications.filter(({ label }) => /^(ski category|best for|category - bindings)$/i.test(label));
  return category.some(({ value }) => /\b(touring|randonnee)\b/.test(normalize(value))) ? "randonnee" : "alpin";
}

export function seasonLabel(value: string): string {
  if (/^20\d{2}$/.test(value)) return `${Number(value) - 1} / ${value}`;
  if (/^\d{4}$/.test(value) && !value.startsWith("20")) {
    return `20${value.slice(0, 2)} / 20${value.slice(2)}`;
  }
  if (/^\d{2}\/\d{2}$/.test(value)) {
    return `20${value.slice(0, 2)} / 20${value.slice(3)}`;
  }
  return value.replace(/\s*\/\s*/g, " / ");
}

export function productSeasons(product: Product): string[] {
  return [...new Set([product.season, ...product.published_seasons].filter((s): s is string => Boolean(s)).map(seasonLabel))];
}

export function kindLabel(kind: Product["kind"]): string {
  return equipmentKinds[kind];
}

export function externalUrl(value: string | null): string | undefined {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) ? url.href : undefined;
  } catch {
    return undefined;
  }
}

const labelTranslations: Record<string, string> = {
  "ability": "Niveau", "age": "Public", "gender": "Public",
  "best for": "Pratique et profil", "catalogue category": "Catégorie fabricant",
  "production year": "Saison fabricant", "length (cm)": "Longueurs (cm)",
  "core": "Noyau", "construction": "Construction", "sidewall": "Chants",
  "radius": "Rayon", "radius (m)": "Rayons (m)", "ski radius": "Rayon de référence",
  "tip": "Spatule", "waist": "Patin", "tail": "Talon", "net weight per unit": "Poids par unité",
  "sidecut tip (mm)": "Spatule par longueur (mm)",
  "sidecut waist (mm)": "Patin par longueur (mm)",
  "sidecut tail (mm)": "Talon par longueur (mm)",
  "ski weight (kg/pair)": "Poids par longueur (kg/paire)",
  "tip dimensions": "Spatule de référence", "waist dimensions": "Patin de référence",
  "tail dimensions": "Talon de référence", "dimensions": "Cotes de référence",
  "shape": "Cotes de référence", "waist width": "Largeur au patin",
  "ski waist dimensions": "Catégorie de largeur", "brake width": "Largeur de frein (mm)",
  "din/iso": "Plage DIN / ISO", "din/iso range": "Plage DIN / ISO",
  "weight": "Poids", "weight - bindings": "Poids de la fixation",
  "weight (g)": "Poids (g)", "ski weight": "Poids du ski",
  "product weight (no plate)": "Poids sans plaque",
  "boot type": "Semelles compatibles", "boots compatibility": "Chaussures compatibles",
  "bindings norm": "Norme de fixation", "bindings boot sole range": "Longueur de semelle compatible",
  "recom. skier's weight": "Poids du skieur conseillé", "skier weight min": "Poids du skieur minimum",
  "skier weight max": "Poids du skieur maximum", "level of practice": "Niveau",
  "ski binding": "Fixation associée", "binding included": "Fixation incluse",
  "includes binding": "Fixation incluse", "open/system": "Système de montage",
  "binding option on product page": "Option de fixation", "technology": "Technologie",
  "ski category": "Catégorie de ski", "category - bindings": "Catégorie de fixation",
  "ski collection": "Gamme", "collection": "Gamme", "series": "Gamme", "ski construction": "Construction du ski",
  "wood core material": "Matériau du noyau", "heel adjustment range": "Plage de réglage de la talonnière",
};

export function translatedLabel(label: string): string {
  return labelTranslations[label.toLowerCase()] ?? label;
}

export function visibleSpecifications(product: Product): { label: string; values: string[] }[] {
  const groups = new Map<string, Set<string>>();
  for (const spec of product.specifications) {
    if (/^(reference|product type|is new|is redesigned|size option|brand category|contentstack)/i.test(spec.label)) continue;
    if (/^(default|storefront catalog|sports$)/i.test(spec.value)) continue;
    const label = translatedLabel(spec.label);
    if (!groups.has(label)) groups.set(label, new Set());
    groups.get(label)!.add(spec.value);
  }
  return [...groups].map(([label, values]) => ({ label, values: [...values] }));
}

export function cardFacts(product: Product): { label: string; value: string }[] {
  const facts: { label: string; value: string }[] = [];
  const labels = product.kind === "ski" || product.kind === "snowboard"
    ? ["Dimensions", "Shape", "Sidecut Waist (mm)", "Waist Dimensions"]
    : ["DIN/ISO", "Din/ISO Range", "Brake Width"];
  const spec = product.specifications.find((s) => labels.some((label) => label.toLowerCase() === s.label.toLowerCase()));
  if (spec) facts.push({ label: translatedLabel(spec.label), value: spec.value });
  const lengths = [...new Set(product.variants.map((v) => v.length_cm).filter((v): v is number => v !== null))].sort((a, b) => a - b);
  if (lengths.length) facts.push({ label: "Longueurs", value: `${lengths[0]}${lengths.length > 1 ? ` à ${lengths.at(-1)}` : ""} cm` });
  else if (product.kind === "binding") {
    const brake = product.specifications.find((s) => s.label.toLowerCase() === "brake width");
    if (brake && brake !== spec) facts.push({ label: "Frein", value: brake.value });
  }
  return facts;
}
