import type { Metadata } from "next";
import Link from "next/link";
import { availableOffers, cardFacts, externalUrl, getProducts, kindLabel, normalize, priceLabel, productDiscipline, productSeasons } from "@/lib/catalog";
import { disciplines, equipmentKinds } from "@/lib/equipment";
import ProductImage from "./product-image";

export const metadata: Metadata = { title: "Catalogue du matériel — sking", description: "Explorez les skis, snowboards, fixations et chaussures." };
export const dynamic = "force-dynamic";

const PAGE_SIZE = 24;
type Params = Record<string, string | string[] | undefined>;
const first = (value: Params[string]) => (Array.isArray(value) ? value[0] : value) ?? "";

export default async function CataloguePage({ searchParams }: { searchParams: Promise<Params> }) {
  const params = await searchParams;
  const products = getProducts();
  const brands = [...new Set(products.map((p) => p.brand))].sort((a, b) => a.localeCompare(b, "fr"));
  const seasons = [...new Set(products.flatMap(productSeasons))].sort().reverse();
  const query = first(params.q).trim().slice(0, 120);
  const type = Object.hasOwn(equipmentKinds, first(params.type)) ? first(params.type) : "";
  const discipline = Object.hasOwn(disciplines, first(params.discipline)) ? first(params.discipline) : "";
  const brand = brands.includes(first(params.marque)) ? first(params.marque) : "";
  const season = seasons.includes(first(params.saison)) || first(params.saison) === "inconnue" ? first(params.saison) : "";
  const sort = ["nom", "prix", "prix-desc"].includes(first(params.tri)) ? first(params.tri) : "";
  const maxPrice = /^\d+(?:\.\d{1,2})?$/.test(first(params.prixmax)) ? Number(first(params.prixmax)) : null;
  const inStock = first(params.stock) === "1";
  const words = normalize(query).split(/\s+/).filter(Boolean);
  const prices = new Map(products.map((p) => [p.id, availableOffers(p)[0]?.price_minor]));
  const filtered = products.filter((product) => {
    const text = normalize(`${product.brand} ${product.name} ${product.manufacturer_ref}`);
    const price = prices.get(product.id);
    return (!type || product.kind === type) && (!discipline || productDiscipline(product) === discipline)
      && (!brand || product.brand === brand) && (!inStock || price !== undefined)
      && (!season || (season === "inconnue" ? productSeasons(product).length === 0 : productSeasons(product).includes(season)))
      && (maxPrice === null || (price !== undefined && price <= maxPrice * 100))
      && words.every((word) => text.includes(word));
  }).sort((a, b) => {
    const first = prices.get(a.id);
    const second = prices.get(b.id);
    const availability = Number(first === undefined) - Number(second === undefined);
    if (sort === "nom") return a.name.localeCompare(b.name, "fr");
    if (sort.startsWith("prix") && first !== undefined && second !== undefined && first !== second) {
      return (first - second) * (sort === "prix-desc" ? -1 : 1);
    }
    return availability || a.brand.localeCompare(b.brand, "fr") || a.name.localeCompare(b.name, "fr");
  });
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const requestedPage = Number(first(params.page));
  const page = Math.min(pages, Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1);
  const displayed = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const queryParams = new URLSearchParams(Object.entries({ q: query, discipline, type, marque: brand, saison: season,
    tri: sort, stock: inStock ? "1" : "", prixmax: maxPrice === null ? "" : String(maxPrice) }).filter(([, value]) => value));
  function urlParams(target: number) {
    const next = new URLSearchParams(queryParams);
    if (target > 1) next.set("page", String(target));
    return next;
  }
  function pageUrl(target: number) {
    const next = urlParams(target);
    return `/catalogue${next.size ? `?${next}` : ""}`;
  }
  const returnParams = urlParams(page);
  const back = returnParams.size ? `?retour=${encodeURIComponent(returnParams.toString())}` : "";

  return <main className="site-shell catalogue-content">
    <header className="catalogue-heading"><h1 className="page-title">Catalogue</h1><p>{products.length} références fabricant · {brands.length} marques</p></header>
    <form key={returnParams.toString()} action="/catalogue" method="get" className="catalogue-filters" role="search">
      <div className="catalogue-search-row"><label className="field"><span>Rechercher un modèle</span><input name="q" type="search" defaultValue={query} maxLength={120} placeholder="Salomon, Black Crows, Burton…" /></label><button type="submit" className="button">Rechercher <span aria-hidden="true">→</span></button></div>
      <div className="catalogue-filter-row">
        <div className="field"><label htmlFor="catalogue-discipline">Discipline</label><select id="catalogue-discipline" name="discipline" defaultValue={discipline}><option value="">Toutes</option>{Object.entries(disciplines).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></div>
        <div className="field"><label htmlFor="catalogue-kind">Équipement</label><select id="catalogue-kind" name="type" defaultValue={type}><option value="">Tous</option>{Object.entries(equipmentKinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></div>
        <div className="field"><label htmlFor="catalogue-brand">Marque</label><select id="catalogue-brand" name="marque" defaultValue={brand}><option value="">Toutes</option>{brands.map((b) => <option key={b} value={b}>{b}</option>)}</select></div>
      </div>
      <details className="profile-details catalogue-extra" open={Boolean(season || maxPrice !== null || sort || inStock)}>
        <summary>Plus de filtres</summary>
        <div className="catalogue-filter-row">
          <div className="field"><label htmlFor="catalogue-season">Saison</label><select id="catalogue-season" name="saison" defaultValue={season}><option value="">Toutes</option>{seasons.map((s) => <option key={s}>{s}</option>)}<option value="inconnue">Saison non publiée</option></select></div>
          <label className="field"><span>Prix maximum (€)</span><input name="prixmax" type="number" min="0" step="0.01" defaultValue={maxPrice ?? ""} placeholder="Sans limite" /></label>
          <div className="field"><label htmlFor="catalogue-sort">Trier par</label><select id="catalogue-sort" name="tri" defaultValue={sort}><option value="">Offres en premier</option><option value="nom">Nom du modèle</option><option value="prix">Prix croissant</option><option value="prix-desc">Prix décroissant</option></select></div>
        </div>
        <label className="checkbox-row"><input name="stock" type="checkbox" value="1" defaultChecked={inStock} /><span>Offres en stock vérifiées uniquement</span></label>
      </details>
    </form>
    <div className="catalogue-results-heading"><h2>{filtered.length} {filtered.length === 1 ? "modèle" : "modèles"}</h2>{queryParams.size > 0 && <Link className="text-link" href="/catalogue">Réinitialiser les filtres</Link>}</div>
    {displayed.length ? <>
      <div className="catalogue-grid">{displayed.map((product) => {
        const facts = cardFacts(product);
        return <Link className="catalogue-card" href={`/catalogue/${product.id}${back}`} key={product.id} prefetch={false}>
          <div className="catalogue-card-visual"><ProductImage src={externalUrl(product.image_url)} name={product.name} kind={product.kind} /></div>
          <div className="catalogue-card-body"><span className="product-brand">{product.brand} · {kindLabel(product.kind)}</span><h3>{product.name}</h3>
            {facts[0] && <p className="catalogue-card-fact">{facts[0].value}</p>}
            {prices.get(product.id) !== undefined ? <p className="catalogue-price">Dès {priceLabel(product)}</p> : <p className="catalogue-muted">Disponibilité à vérifier</p>}
          </div>
        </Link>;
      })}</div>
      {pages > 1 && <nav className="catalogue-pagination" aria-label="Pagination du catalogue">
        {page > 1 ? <Link href={pageUrl(page - 1)}>← Précédent</Link> : <span />}
        <span aria-current="page">Page {page} sur {pages}</span>
        {page < pages ? <Link href={pageUrl(page + 1)}>Suivant →</Link> : <span />}
      </nav>}
    </> : <div className="catalogue-empty"><h3>Aucun modèle trouvé</h3><p>Essayez un autre nom ou élargissez les filtres.</p></div>}
  </main>;
}
