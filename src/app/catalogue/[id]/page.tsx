import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { availableOffers, externalUrl, getProducts, kindLabel, priceLabel, productSeasons, translatedLabel, visibleSpecifications } from "@/lib/catalog";
import ProductImage from "../product-image";

export const dynamic = "force-dynamic";
type Params = Promise<{ id: string }>;
function findProduct(id: string) { return getProducts().find((product) => String(product.id) === id); }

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
  const collected = new Intl.DateTimeFormat("fr-FR", { dateStyle: "long", timeZone: "Europe/Paris" }).format(new Date(product.collected_at));

  return <main className="catalogue-container catalogue-detail">
    <Link href={back} className="catalogue-back">← Retour au catalogue</Link>
    <div className="catalogue-product-intro">
      <div className="catalogue-product-visual"><ProductImage src={externalUrl(product.image_url)} name={product.name} kind={product.kind} /></div>
      <section className="catalogue-product-heading">
        <p className="catalogue-eyebrow">{product.brand} <span>· {kindLabel(product.kind)}</span></p>
        <h1>{product.name}</h1>
        <p className="catalogue-price">À partir de {priceLabel(product)}</p>
        <dl className="catalogue-product-identity"><div><dt>Référence fabricant</dt><dd>{product.manufacturer_ref}</dd></div><div><dt>Saison fabricant</dt><dd>{seasons.length ? seasons.join(" · ") : "Non publiée par le fabricant"}</dd></div></dl>
        {product.source_kind === "catalogue_listing" && <div className="catalogue-data-note"><strong>Fiche à enrichir</strong><p>Cette référence est identifiée dans le catalogue du fabricant. Ses caractéristiques détaillées restent à compléter.</p></div>}
        {primarySource && <a href={primarySource} target="_blank" rel="noopener noreferrer" className="catalogue-primary-link">{product.source_kind === "catalogue_listing" ? "Voir le catalogue fabricant" : "Consulter la fiche fabricant"} <span aria-hidden="true">↗</span></a>}
        <p className="catalogue-date">Source consultée le {collected}.</p>
      </section>
    </div>

    <div className="catalogue-product-sections">
      <section className="catalogue-specifications"><h2>Caractéristiques</h2>
        {product.source_kind === "catalogue_listing" ? <p className="catalogue-muted">Les informations techniques de ce modèle seront ajoutées dès qu’une fiche fabricant sera disponible.</p> : specifications.length > 0 ? <dl className="catalogue-spec-list">{specifications.map((spec) => <div key={spec.label}><dt>{spec.label}</dt><dd>{spec.values.join(" · ")}</dd></div>)}</dl> : <p className="catalogue-muted">Les caractéristiques détaillées de ce modèle restent à compléter.</p>}
        {specifications.some((spec) => spec.values.some((value) => value.includes(" | "))) && <p className="catalogue-table-note">Les valeurs séparées par « | » suivent l’ordre des longueurs publié par le fabricant. Les unités et précisions de poids sont conservées.</p>}
      </section>
      <section className="catalogue-variants"><h2>{product.kind === "ski" ? "Longueurs et variantes" : "Variantes"}</h2>
        <details className="catalogue-identifiers" open><summary>Prix et disponibilités</summary><p className="catalogue-muted">Prix de l’article présenté par le fabricant. Vérifiez le contenu du pack, la taille et la livraison avant l’achat.</p><ul className="catalogue-offers">{offers.map((offer, i) => {
          const variant = product.variants.find((v) => v.variant_key === offer.variant_key || v.manufacturer_ref === offer.variant_key);
          const size = variant ? [variant.length_cm ? `${variant.length_cm} cm` : variant.brake_width_mm ? `Frein ${variant.brake_width_mm} mm` : variant.size_label, variant.color].filter(Boolean).join(" · ") : offer.variant_key ? `Réf. ${offer.variant_key}` : "Taille à vérifier";
          const checked = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeZone: "Europe/Paris" }).format(new Date(offer.checked_at));
          return <li key={`${offer.source_url}-${offer.variant_key}-${i}`}><a href={externalUrl(offer.source_url)} target="_blank" rel="noopener noreferrer"><strong>{new Intl.NumberFormat("fr-FR", { style: "currency", currency: offer.currency }).format(offer.price_minor / 100)}</strong> · {size} ↗</a><small>{offer.seller} · marché {offer.market} · en stock le {checked}</small></li>;
        })}</ul></details>
        {product.variants.length > 0 ? <>
          <div className="catalogue-table-scroll" role="region" aria-label="Variantes du modèle" tabIndex={0}><table className="catalogue-variant-table"><thead><tr><th scope="col">{product.kind === "ski" ? "Longueur / taille" : "Taille / frein"}</th><th scope="col">Couleur</th><th scope="col">Détails fabricant</th></tr></thead><tbody>{product.variants.map((variant) => {
            const size = variant.length_cm !== null ? `${variant.length_cm} cm` : variant.brake_width_mm !== null ? `${variant.brake_width_mm} mm` : variant.size_label ?? "Non précisée";
            const details = Object.entries(variant.attributes).filter(([label]) => !["size", "color", "brake width", "length", "variant source url"].includes(label.toLowerCase()));
            return <tr key={variant.variant_key}><th scope="row">{size}</th><td>{variant.color ?? "Non précisée"}</td><td>{details.length ? <dl>{details.map(([label, value]) => <div key={label}><dt>{translatedLabel(label)}</dt><dd>{value}</dd></div>)}</dl> : <span className="catalogue-muted">Non renseignés</span>}</td></tr>;
          })}</tbody></table></div>
          {product.variants.some((v) => v.manufacturer_ref || v.gtin) && <details className="catalogue-identifiers"><summary>Références et codes-barres des variantes</summary><div className="catalogue-table-scroll"><table className="catalogue-variant-table"><thead><tr><th scope="col">Variante</th><th scope="col">Référence</th><th scope="col">GTIN / EAN</th></tr></thead><tbody>{product.variants.filter((v) => v.manufacturer_ref || v.gtin).map((variant) => <tr key={variant.variant_key}><td>{[variant.size_label, variant.color].filter(Boolean).join(" · ") || "Taille unique"}</td><td>{variant.manufacturer_ref ?? "—"}</td><td>{variant.gtin ?? "—"}</td></tr>)}</tbody></table></div></details>}
        </> : <p className="catalogue-muted">Les variantes de cette référence ne sont pas renseignées.</p>}
        <div className="catalogue-sources"><h2>Sources</h2><ul>{sourceUrls.map((url) => {
          const source = new URL(url);
          const locale = source.pathname.split("/")[1];
          return <li key={url}><a href={url} target="_blank" rel="noopener noreferrer">{source.hostname.replace(/^www\./, "")}{locale ? ` · ${locale.toUpperCase()}` : ""} <span aria-hidden="true">↗</span></a></li>;
        })}</ul><p className="catalogue-date">Informations relevées le {collected}. Consultez le fabricant pour les données les plus récentes.</p></div>
      </section>
    </div>
  </main>;
}
