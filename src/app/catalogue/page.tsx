import type { Metadata } from "next";
import Link from "next/link";
import { availableOffers, cardFacts, externalUrl, getProducts, kindLabel, normalize, priceLabel, productSeasons } from "@/lib/catalog";
import ProductImage from "./product-image";

export const metadata: Metadata = { title: "Le catalogue de skis et fixations — sking", description: "Explorez les skis et fixations du catalogue sking. Recherchez par modèle, marque et saison, et consultez les caractéristiques fabricants." };
export const dynamic = "force-dynamic";

type SearchParams = Record<string, string | string[] | undefined>;
const PAGE_SIZE = 24;
function first(value: string | string[] | undefined): string { return Array.isArray(value) ? value[0] ?? "" : value ?? ""; }

export default async function CataloguePage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const params = await searchParams;
  const products = getProducts();
  const brands = [...new Set(products.map((p) => p.brand))].sort((a, b) => a.localeCompare(b, "fr"));
  const seasons = [...new Set(products.flatMap(productSeasons))].sort((a, b) => b.localeCompare(a));
  const query = first(params.q).trim().slice(0, 120);
  const type = ["ski", "binding"].includes(first(params.type)) ? first(params.type) : "";
  const brand = brands.includes(first(params.marque)) ? first(params.marque) : "";
  const season = seasons.includes(first(params.saison)) || first(params.saison) === "inconnue" ? first(params.saison) : "";
  const sort = ["nom", "prix", "prix-desc"].includes(first(params.tri)) ? first(params.tri) : "marque";
  const maxPrice = /^\d+(?:\.\d{1,2})?$/.test(first(params.prixmax)) ? Number(first(params.prixmax)) : null;
  const words = normalize(query).split(/\s+/).filter(Boolean);
  const filtered = products.filter((product) => {
    const text = normalize(`${product.brand} ${product.name} ${product.manufacturer_ref}`);
    return (!type || product.kind === type) && (!brand || product.brand === brand)
      && (!season || (season === "inconnue" ? productSeasons(product).length === 0 : productSeasons(product).includes(season)))
      && (maxPrice === null || availableOffers(product)[0].price_minor <= maxPrice * 100)
      && words.every((word) => text.includes(word));
  }).sort((a, b) => sort.startsWith("prix") ? (availableOffers(a)[0].price_minor - availableOffers(b)[0].price_minor) * (sort === "prix-desc" ? -1 : 1)
    : sort === "nom" ? a.name.localeCompare(b.name, "fr")
    : a.brand.localeCompare(b.brand, "fr") || a.name.localeCompare(b.name, "fr"));
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const requestedPage = Number(first(params.page));
  const page = Math.min(pages, Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1);
  const displayed = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const active = Boolean(query || type || brand || season || maxPrice !== null);
  const queryParams = new URLSearchParams();
  if (query) queryParams.set("q", query);
  if (type) queryParams.set("type", type);
  if (brand) queryParams.set("marque", brand);
  if (season) queryParams.set("saison", season);
  if (sort !== "marque") queryParams.set("tri", sort);
  if (maxPrice !== null) queryParams.set("prixmax", String(maxPrice));
  function pageUrl(target: number) {
    const next = new URLSearchParams(queryParams);
    if (target > 1) next.set("page", String(target));
    return `/catalogue${next.size ? `?${next}` : ""}`;
  }
  const returnParams = new URLSearchParams(queryParams);
  if (page > 1) returnParams.set("page", String(page));
  const skis = products.filter((p) => p.kind === "ski").length;

  return <main>
    <section className="catalogue-hero">
      <div className="catalogue-container catalogue-hero-inner"><div>
        <p className="catalogue-eyebrow">LE CATALOGUE</p>
        <h1>Explorez le matériel.</h1>
        <p className="catalogue-hero-copy">Des skis et des fixations disponibles à la vente, avec des prix en euros vérifiés auprès des fabricants.</p>
      </div><p className="catalogue-total"><strong>{products.length}</strong><span>références · {brands.length} marques</span></p></div>
    </section>
    <div className="catalogue-container catalogue-content">
      <form key={returnParams.toString()} action="/catalogue" method="get" className="catalogue-filters" role="search">
        <div className="catalogue-search-row"><label htmlFor="catalogue-search" className="catalogue-search-label"><span>Rechercher un modèle</span><input id="catalogue-search" name="q" type="search" defaultValue={query} maxLength={120} placeholder="QST, Pivot, Mindbender…" /></label><button type="submit" className="catalogue-search-button">Rechercher <span aria-hidden="true">→</span></button></div>
        <div className="catalogue-filter-row">
          <label>Équipement<select name="type" defaultValue={type}><option value="">Tous les équipements</option><option value="ski">Skis ({skis})</option><option value="binding">Fixations ({products.length - skis})</option></select></label>
          <label>Marque<select name="marque" defaultValue={brand}><option value="">Toutes les marques</option>{brands.map((b) => <option key={b} value={b}>{b}</option>)}</select></label>
          <label>Saison fabricant<select name="saison" defaultValue={season}><option value="">Toutes les saisons</option>{seasons.map((s) => <option key={s} value={s}>{s}</option>)}<option value="inconnue">Saison non publiée</option></select></label>
          <label>Prix maximum (€)<input name="prixmax" type="number" min="0" step="0.01" defaultValue={maxPrice ?? ""} placeholder="Sans limite" /></label>
          <label>Trier par<select name="tri" defaultValue={sort}><option value="marque">Marque, puis modèle</option><option value="nom">Nom du modèle</option><option value="prix">Prix croissant</option><option value="prix-desc">Prix décroissant</option></select></label>
        </div>
        <div className="catalogue-filter-actions"><span>Appliquez les filtres avec « Rechercher ».</span>{active && <Link href="/catalogue">Effacer les filtres ×</Link>}</div>
      </form>
      <div className="catalogue-results-heading"><h2>{filtered.length} {filtered.length === 1 ? "référence" : "références"}{brand ? ` ${brand}` : ""}</h2><p>Disponibilité vérifiée depuis moins de 7 jours · selon taille et marché</p></div>
      {displayed.length ? <>
        <div className="catalogue-grid">{displayed.map((product) => {
          const seasons = productSeasons(product);
          const facts = cardFacts(product);
          const back = returnParams.size ? `?retour=${encodeURIComponent(returnParams.toString())}` : "";
          return <Link className="catalogue-card" href={`/catalogue/${product.id}${back}`} key={product.id} prefetch={false}>
            <div className="catalogue-card-visual"><span className="catalogue-kind">{kindLabel(product.kind)}</span><ProductImage src={externalUrl(product.image_url)} name={product.name} kind={product.kind} /></div>
            <div className="catalogue-card-body"><div className="catalogue-card-meta"><span>{product.brand}</span><span>{seasons.length ? seasons.join(" · ") : "Saison non publiée"}</span></div><h3>{product.name}</h3>
              <p className="catalogue-price">À partir de {priceLabel(product)}</p>
              {product.source_kind === "catalogue_listing" ? <p className="catalogue-incomplete">Caractéristiques à compléter</p> : <dl className="catalogue-card-facts">{facts.map((fact) => <div key={fact.label}><dt>{fact.label}</dt><dd>{fact.value}</dd></div>)}</dl>}
              <span className="catalogue-card-link">Découvrir le modèle <span aria-hidden="true">↗</span></span>
            </div>
          </Link>;
        })}</div>
        {pages > 1 && <nav className="catalogue-pagination" aria-label="Pagination du catalogue">
          {page > 1 ? <Link href={pageUrl(page - 1)} scroll>← Précédent</Link> : <span />}
          <span aria-current="page">Page {page} sur {pages}</span>
          {page < pages ? <Link href={pageUrl(page + 1)} scroll>Suivant →</Link> : <span />}
        </nav>}
      </> : <div className="catalogue-empty"><h3>{products.length ? "Aucun modèle trouvé." : "Disponibilités en cours de vérification"}</h3><p>{products.length ? "Essayez un autre nom ou élargissez vos filtres." : "Les offres apparaîtront dès leur confirmation par les fabricants."}</p>{products.length > 0 && <Link href="/catalogue" className="catalogue-primary-link">Voir tout le catalogue →</Link>}</div>}
    </div>
  </main>;
}
