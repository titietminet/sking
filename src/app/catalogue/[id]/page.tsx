import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { availableOffers, externalUrl, getProducts, kindLabel, priceLabel, productDiscipline, productSeasons, translatedLabel, visibleSpecifications } from "@/lib/catalog";
import { disciplines } from "@/lib/equipment";
import ProductImage from "../product-image";

export const dynamic = "force-dynamic";
type Params = Promise<{ id: string }>;
function findProduct(id: string) { return getProducts().find((product) => String(product.id) === id); }
const date = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeZone: "Europe/Paris" });
const currency = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" });

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const product = findProduct((await params).id);
  return { title: product ? `${product.name} — ${product.brand} — sking` : "Modèle introuvable — sking" };
}

export default async function ProductPage({ params, searchParams }: { params: Params; searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const product = findProduct((await params).id);
  if (!product) notFound();
  const query = await searchParams;
  const rawBack = typeof query.retour === "string" ? query.retour.slice(0, 1500) : "";
  const back = rawBack ? `/catalogue?${new URLSearchParams(rawBack)}` : "/catalogue";
  const seasons = productSeasons(product);
  const offers = availableOffers(product);
  const specifications = visibleSpecifications(product);
  const sourceUrls = [...new Set(product.retrieved_source_urls)].filter((url) => externalUrl(url));
  const primarySource = externalUrl(product.source_kind === "catalogue_listing" ? sourceUrls[0] : product.source_url);
  const hasLengths = product.kind === "ski" || product.kind === "snowboard";
  const variants = new Map(product.variants.flatMap((variant) => [variant.variant_key, variant.manufacturer_ref].filter(Boolean).map((key) => [key, variant])));

  return <main className="site-shell catalogue-detail">
    <Link href={back} className="text-link back-link">← Retour au catalogue</Link>
    <header className="catalogue-product-intro">
      <div className="catalogue-product-visual"><ProductImage src={externalUrl(product.image_url)} name={product.name} kind={product.kind} eager /></div>
      <div className="catalogue-product-heading">
        <p className="product-brand">{product.brand} · {disciplines[productDiscipline(product)]} · {kindLabel(product.kind)}</p>
        <h1 className="page-title">{product.name}</h1>
        <p className={offers.length ? "catalogue-price" : "catalogue-muted"}>{offers.length ? `Dès ${priceLabel(product)}` : "Prix et disponibilité à vérifier"}</p>
        {seasons.length > 0 && <p className="catalogue-muted">Saison {seasons.join(" · ")}</p>}
        <p className="catalogue-muted">Référence {product.manufacturer_ref}</p>
        {primarySource && <a href={primarySource} target="_blank" rel="noopener noreferrer" className="button">{product.source_kind === "catalogue_listing" ? "Voir le catalogue fabricant" : "Voir la fiche fabricant"} ↗</a>}
      </div>
    </header>
    <div className="catalogue-product-sections">
      <section className="catalogue-panel"><h2>Caractéristiques</h2>
        {specifications.length > 0 ? <dl className="catalogue-spec-list">{specifications.map((spec) => <div key={spec.label}><dt>{spec.label}</dt><dd>{spec.values.join(" · ")}</dd></div>)}</dl> : <p className="catalogue-muted">Les caractéristiques détaillées restent à compléter.</p>}
        {specifications.some((spec) => spec.values.some((value) => value.includes(" | "))) && <p className="catalogue-muted">Les valeurs séparées par « | » suivent l’ordre des longueurs du fabricant.</p>}
      </section>
      <section className="catalogue-panel"><h2>Prix et disponibilités</h2>
        {offers.length ? <><p className="catalogue-muted">Offres en euros relevées depuis moins de sept jours.</p><ul className="catalogue-offers">{offers.slice(0, 8).map((offer) => {
          const variant = variants.get(offer.variant_key);
          const label = variant?.brake_width_mm ? `Frein ${variant.brake_width_mm} mm`
            : variant?.length_cm && product.kind === "ski" ? `${variant.length_cm.toLocaleString("fr-FR")} cm` : variant?.size_label;
          const size = [label, variant?.color].filter(Boolean).join(" · ") || offer.variant_key || "Taille à vérifier";
          return <li key={`${offer.source_url}-${offer.variant_key}`}><a className="text-link" href={externalUrl(offer.source_url)} target="_blank" rel="noopener noreferrer">{currency.format(offer.price_minor / 100)} · {size} ↗</a><small>Relevé le {date.format(new Date(offer.checked_at))}</small></li>;
        })}</ul>{offers.length > 8 && primarySource && <p className="catalogue-muted"><a href={primarySource} target="_blank" rel="noopener noreferrer">Consulter les autres offres chez le fabricant ↗</a></p>}</> : <p className="catalogue-muted">Aucune offre récente vérifiée pour ce modèle.</p>}
      </section>
    </div>
    {product.variants.length > 0 && <details className="catalogue-panel catalogue-disclosure"><summary>{hasLengths ? "Longueurs et variantes" : "Tailles et variantes"}</summary>
      <div className="catalogue-table-scroll" role="region" aria-label="Variantes du modèle" tabIndex={0}><table className="catalogue-variant-table"><thead><tr><th scope="col">Taille</th><th scope="col">Couleur</th><th scope="col">Détails fabricant</th><th scope="col">Référence</th></tr></thead><tbody>{product.variants.map((variant) => {
        const size = hasLengths && variant.length_cm !== null && product.kind === "ski" ? `${variant.length_cm.toLocaleString("fr-FR")} cm` : variant.brake_width_mm !== null ? `${variant.brake_width_mm} mm` : variant.size_label ?? "—";
        const details = Object.entries(variant.attributes).filter(([label]) => !["size", "color", "brake width", "length", "variant source url"].includes(label.toLowerCase()));
        return <tr key={variant.variant_key}><th scope="row">{size}</th><td>{variant.color ?? "—"}</td><td>{details.map(([label, value]) => <div key={label}>{translatedLabel(label)} · {value}</div>)}</td><td>{variant.manufacturer_ref ?? variant.gtin ?? "—"}</td></tr>;
      })}</tbody></table></div>
    </details>}
    <details className="catalogue-panel catalogue-disclosure"><summary>Sources fabricant</summary><ul className="catalogue-offers">{sourceUrls.map((url) => <li key={url}><a href={url} target="_blank" rel="noopener noreferrer">{new URL(url).hostname.replace(/^www\./, "")} ↗</a></li>)}</ul><p className="catalogue-muted">Informations relevées le {date.format(new Date(product.collected_at))}.</p></details>
  </main>;
}
