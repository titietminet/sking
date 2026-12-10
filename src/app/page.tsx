"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import ProductImage from "./catalogue/product-image";
import { disciplines, type Discipline } from "@/lib/equipment";

type Mode = "duo" | "ski_only";
type Profile = {
  discipline: Discipline; terrain: string; level: string; height: string; weight: string;
  mode: Mode; budget: string; priority: string; touring: string; pace: string;
  norm: string; sole: string; din: string; pointure: string; inserts: string; boots: boolean;
};
type Item = {
  name: string; brand: string; catalogue_url: string; image_url?: string | null;
  offer_url?: string | null; price_minor?: number | null; size_label?: string | null; length_cm?: number | null;
};
type Setup = {
  id: string; tier?: "budget" | "upgrade" | "value"; ski: Item; binding: Item | null;
  total_price_minor: number | null; waist_mm: number; radius_m?: number | null;
  price_scope: "pack" | "duo" | "ski_only"; included_equipment?: string;
  budget_delta_minor?: number | null; reasons: string[]; comparison?: string[]; tradeoffs: string[];
  checks: { label: string; status: "pass" | "pending" }[]; warnings: string[];
  pack_alternative?: { binding_name: string; price_minor: number; offer_url: string } | null;
};
type Recommendation = {
  discipline: Discipline; mode: Mode; recommendations: Setup[]; technical_options: Setup[];
  boot_suggestions: (Item & { reason: string })[]; message: string;
  target_length_cm: number | null; budget_minor: number | null;
};

const initialProfile: Profile = {
  discipline: "alpin", terrain: "all_mountain", level: "2", height: "", weight: "", mode: "duo", budget: "",
  touring: "equilibre", priority: "equilibre", pace: "equilibre", norm: "unknown", sole: "", din: "",
  pointure: "", inserts: "unknown", boots: false,
};
const terrainChoices: [string, string][] = [
  ["piste", "Piste"], ["all_mountain", "Polyvalent"], ["freeride", "Freeride"], ["freestyle", "Freestyle"],
];
const priorityChoices: Record<string, [string, string][]> = {
  piste: [["virages_courts", "Virages courts"], ["grandes_courbes", "Grandes courbes"]],
  all_mountain: [["piste", "Plus orienté piste"], ["neige_souple", "Plus de neige souple"]],
  freeride: [["neige_variable", "Neige variable"], ["neige_profonde", "Neige profonde"]],
};
const tierLabels = {budget: "Choix principal", value: "Option économique", upgrade: "Alternative supérieure"};
const currency = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 2 });
const euros = (minor: number) => currency.format(minor / 100);

function equipmentSize(item: Item, discipline: Discipline) {
  if (discipline === "snowboard" && item.size_label) return item.size_label;
  return item.length_cm == null ? item.size_label ?? null : `${item.length_cm.toLocaleString("fr-FR")} cm`;
}

function NumberField({ id, label, unit, value, min, max, placeholder, onChange, required, step = "any" }: {
  id?: string; label: string; unit: string; value: string; min: number; max: number; placeholder?: string;
  onChange: (value: string) => void; required?: boolean; step?: string;
}) {
  return <label className="field">
    <span>{label}{unit && <span className="visually-hidden"> ({unit})</span>}</span>
    <span className="number-field">
      <input id={id} type="number" inputMode="decimal" min={min} max={max} step={step} value={value}
        required={required} placeholder={placeholder} onChange={(event) => onChange(event.target.value)} />
      {unit && <span aria-hidden="true">{unit}</span>}
    </span>
  </label>;
}

function SelectField({ label, value, options, onChange, wideOnMobile }: {
  label: string; value: string; options: [string, string][]; onChange: (value: string) => void; wideOnMobile?: boolean;
}) {
  const id = useId();
  return <div className={wideOnMobile ? "field select-field select-field-wide" : "field select-field"}>
    <label htmlFor={id}>{label}</label>
    <select id={id} value={value} onChange={(event) => onChange(event.target.value)}>
      {options.map(([key, text]) => <option value={key} key={key}>{text}</option>)}
    </select>
  </div>;
}

function SetupCard({ item, discipline, budgetMinor, saved, onSave }: {
  item: Setup; discipline: Discipline; budgetMinor: number | null; saved: boolean; onSave: () => void;
}) {
  const board = discipline === "snowboard";
  const size = equipmentSize(item.ski, discipline);
  const [mainReason, ...otherReasons] = [...(item.comparison ?? []), ...item.reasons];
  const detailLines = [...new Set([
    ...otherReasons,
    ...item.checks.map((check) => check.status === "pending" ? `${check.label} à confirmer` : check.label),
    ...item.warnings,
    ...item.tradeoffs,
  ])];
  const partialPrice = item.price_scope !== "pack" ? item.ski.price_minor : null;
  const price = item.total_price_minor ?? partialPrice;
  const equipmentOnly = board ? "Planche seule" : "Skis seuls";
  const priceLabel = item.total_price_minor === null ? equipmentOnly : {
    pack: "Prix du pack", duo: board ? "Planche et fixation" : "Skis et fixations", ski_only: equipmentOnly,
  }[item.price_scope];
  const delta = item.budget_delta_minor;
  const partialOverBudget = item.total_price_minor === null && price != null && budgetMinor != null && price > budgetMinor;
  const bindingOffer = item.binding?.price_minor != null && item.binding.offer_url;
  const needsWorkshop = item.checks.some((check) => check.status === "pending");

  return <article className={item.tier === "budget" ? "result-card result-card-featured" : "result-card"}>
    <div className="result-card-main">
      <div className="result-product-photo"><ProductImage key={item.ski.catalogue_url} src={item.ski.image_url ?? undefined} name={item.ski.name} kind={board ? "snowboard" : "ski"} eager={item.tier === "budget"} /></div>
      <div className="result-product">
        <p className="product-brand">{item.tier ? <>{tierLabels[item.tier]} <span>·</span> </> : null}{item.ski.brand}</p>
        <h3><Link href={item.ski.catalogue_url}>{item.ski.name}</Link></h3>
        <p className="result-specs">{size && <>{size} <span>·</span> </>}Patin {item.waist_mm.toLocaleString("fr-FR")} mm{item.radius_m != null && <> <span>·</span> Rayon {item.radius_m.toLocaleString("fr-FR")} m</>}</p>
        {item.included_equipment && <p className="setup-binding">{item.included_equipment}</p>}
        {item.binding && <p className="setup-binding">Avec <Link href={item.binding.catalogue_url}>{item.binding.name}</Link>{item.binding.size_label ? ` · ${item.binding.size_label}` : ""}</p>}
      </div>
      <div className="result-buy">
        <div className="result-cost">
          {price == null ? <p className="price-unknown">Prix à vérifier</p> : <>
            <p className="result-price-label">{priceLabel}</p>
            <strong className="result-price">{euros(price)}</strong>
          </>}
          {delta != null && <small>{delta === 0 ? "Au budget cible" : `${euros(Math.abs(delta))} ${delta > 0 ? "au-dessus du budget" : "sous le budget"}`}</small>}
          {partialOverBudget && <small>Au-dessus du budget cible</small>}
        </div>
        {needsWorkshop && <p className="result-check-note">Compatibilité à confirmer en atelier.</p>}
        <div className="result-actions">
          {item.ski.offer_url
            ? <a className="button" href={item.ski.offer_url} target="_blank" rel="noopener noreferrer">{item.price_scope === "pack" ? "Voir le pack" : board ? "Voir la planche" : "Voir le ski"} <span aria-hidden="true">↗</span></a>
            : <Link className="button button-outline" href={item.ski.catalogue_url}>Voir la fiche <span aria-hidden="true">→</span></Link>}
          <button className="button button-outline save-choice" type="button" aria-pressed={saved} onClick={onSave}>{saved ? "✓ Enregistré" : "Enregistrer"}</button>
        </div>
        {bindingOffer && <div className="result-secondary-actions">
          {bindingOffer && <a href={bindingOffer} target="_blank" rel="noopener noreferrer">Voir la fixation ↗</a>}
        </div>}
      </div>
      {mainReason && <p className="result-reason">{mainReason}</p>}
    </div>
    {(detailLines.length > 0 || item.pack_alternative) && <details className="result-details">
      <summary>Détails et points à vérifier</summary>
      {detailLines.length > 0 && <ul>{detailLines.map((line) => <li key={line}>{line}</li>)}</ul>}
      {item.pack_alternative && <p><a href={item.pack_alternative.offer_url} target="_blank" rel="noopener noreferrer">Voir aussi le pack avec {item.pack_alternative.binding_name} à {euros(item.pack_alternative.price_minor)} ↗</a></p>}
    </details>}
  </article>;
}

export default function Home() {
  const [profile, setProfile] = useState(initialProfile);
  const [result, setResult] = useState<Recommendation | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState<string[]>([]);
  const focus = useRef<string | null>(null);
  const board = profile.discipline === "snowboard";
  const touring = profile.discipline === "randonnee";
  const name = board ? "Snowboard" : "Skis";

  useEffect(() => {
    if (!focus.current) return;
    const target = document.getElementById(focus.current);
    const details = target?.closest("details");
    if (details) details.open = true;
    target?.focus({ preventScroll: true });
    if (result) window.scrollTo(0, 0);
    else target?.scrollIntoView({ block: "start" });
    focus.current = null;
  }, [result]);

  useEffect(() => {
    try {
      const stored: unknown = JSON.parse(localStorage.getItem("sking-saved") ?? "[]");
      if (Array.isArray(stored)) setSaved(stored.filter((id): id is string => typeof id === "string").slice(-100));
    } catch { /* The browser may disable local storage. */ }
  }, []);

  function update<K extends keyof Profile>(field: K, value: Profile[K]) {
    setProfile((current) => ({ ...current, [field]: value }));
  }

  function save(id: string) {
    const next = saved.includes(id) ? saved.filter((previous) => previous !== id) : [...saved, id].slice(-100);
    setSaved(next);
    try { localStorage.setItem("sking-saved", JSON.stringify(next)); } catch { /* The selection is still kept in memory. */ }
  }

  function editProfile(target = "profil") {
    setError("");
    focus.current = target;
    setResult(null);
  }

  async function submit(event?: FormEvent<HTMLFormElement>, mode = profile.mode) {
    event?.preventDefault();
    setError("");
    setIsSubmitting(true);
    try {
      const response = await fetch("/api/recommendations", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          discipline: profile.discipline, mode, taille_cm: Number(profile.height), poids_kg: Number(profile.weight),
          niveau: Number(profile.level), style: touring ? "all_mountain" : profile.terrain,
          budget: profile.budget ? Number(profile.budget) : null, rythme: profile.pace,
          priorite: !board && !touring ? profile.priority : "equilibre", priorite_rando: profile.touring,
          norme_semelle: !board && !touring && mode === "duo" ? profile.norm : "unknown",
          semelle_mm: !board && !touring && mode === "duo" && profile.sole ? Number(profile.sole) : null,
          din: !board && !touring && mode === "duo" && profile.din ? Number(profile.din) : null,
          pointure_eu: board && profile.pointure ? Number(profile.pointure) : null,
          inserts_tech: touring && mode === "duo" ? profile.inserts : "unknown", inclure_chaussures: profile.boots,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error ?? "La sélection est momentanément indisponible.");
      update("mode", mode);
      focus.current = "selection";
      setResult(data as Recommendation);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "La sélection est momentanément indisponible.");
    } finally {
      setIsSubmitting(false);
    }
  }

  return <>
    <header className="site-header"><div className="site-shell">
      <Link className="wordmark" href="/" aria-label="sking, accueil" onClick={result ? (event) => { event.preventDefault(); editProfile(); } : undefined}>sking<span>.</span></Link>
      <nav aria-label="Navigation principale"><Link href="/" aria-current="page" onClick={result ? (event) => { event.preventDefault(); editProfile(); } : undefined}>Ma sélection</Link><Link href="/catalogue">Catalogue <span aria-hidden="true">↗</span></Link></nav>
    </div></header>
    <p className="visually-hidden" role="status">{isSubmitting ? "Recherche de votre équipement en cours." : ""}</p>
    {!result ? <main className="site-shell home-layout">
      <section className="home-intro" aria-labelledby="page-title">
        <h1 id="page-title">Trouvez votre<br className="desktop-break" /> équipement.</h1>
        <p>Comparez les modèles selon votre pratique, votre gabarit et votre budget.</p>
        <div className="home-image" aria-hidden="true" />
        <Link className="text-link intro-link" href="/catalogue">Explorer le catalogue <span aria-hidden="true">↗</span></Link>
      </section>
      <form className="profile-form" id="profil" aria-labelledby="profile-title" aria-busy={isSubmitting} tabIndex={-1} onSubmit={submit}>
        <div className="profile-heading"><h2 id="profile-title">Votre profil</h2><p>Pour les adultes</p></div>
        <fieldset className="practice-field"><legend>Discipline</legend><div className="segments">
          {Object.entries(disciplines).map(([key, label]) => <label key={key}>
            <input name="discipline" type="radio" value={key} checked={profile.discipline === key}
              onChange={() => setProfile((current) => ({ ...current, discipline: key as Discipline, terrain: "all_mountain", priority: "equilibre" }))} />
            <span>{label}</span>
          </label>)}
        </div></fieldset>
        <div className="fields-grid primary-fields">
          <NumberField label="Taille" unit="cm" min={140} max={210} placeholder="178" required value={profile.height} onChange={(value) => update("height", value)} />
          <NumberField label="Poids" unit="kg" min={40} max={150} placeholder="75" required value={profile.weight} onChange={(value) => update("weight", value)} />
          <SelectField wideOnMobile={touring} label={touring ? "Priorité en randonnée" : "Terrain principal"} value={touring ? profile.touring : profile.terrain}
            options={touring ? [["montee", "Montée et légèreté"], ["equilibre", "Montée et descente"], ["descente", "Descente et portance"]] : terrainChoices.slice(0, board ? 4 : 3)}
            onChange={(value) => setProfile((current) => touring ? { ...current, touring: value } : { ...current, terrain: value, priority: "equilibre" })} />
          <SelectField label="Niveau" value={profile.level} options={[["1", "Débutant"], ["2", "Intermédiaire"], ["3", "Confirmé"], ["4", "Expert"]]} onChange={(value) => update("level", value)} />
          <SelectField wideOnMobile label="Équipement" value={profile.mode} options={[["duo", `${name} + fixations`], ["ski_only", board ? "Planche seule" : "Skis seuls"]]} onChange={(value) => update("mode", value as Mode)} />
          {board && <NumberField label="Pointure (facultatif)" unit="EU" min={34} max={52} placeholder="43" value={profile.pointure} onChange={(value) => update("pointure", value)} />}
        </div>
        <details className="profile-details profile-options" onInvalidCapture={(event) => { event.currentTarget.open = true; }}>
          <summary>
            <span>Budget et options</span>
            {profile.budget && <small>{euros(Number(profile.budget) * 100)}</small>}
          </summary>
          <div className="fields-grid">
            <NumberField id="budget-cible" label="Budget cible (facultatif)" unit="€" min={100} max={10000} placeholder="Sans plafond" value={profile.budget} onChange={(value) => update("budget", value)} />
            {!touring && <SelectField label="Rythme" value={profile.pace} options={[["equilibre", "Équilibré"], ["tranquille", "Tranquille"], ["sportif", "Sportif"]]} onChange={(value) => update("pace", value)} />}
            {touring && <SelectField label="Chaussures avec inserts tech" value={profile.inserts} options={[["unknown", "À déterminer"], ["yes", "Oui"], ["no", "Non"]]} onChange={(value) => update("inserts", value)} />}
            {!board && !touring && <><SelectField label="Préférence de terrain" value={profile.priority} options={[["equilibre", "Sans préférence"], ...(priorityChoices[profile.terrain] ?? [])]} onChange={(value) => update("priority", value)} />
              {profile.mode === "duo" && <>
                <SelectField label="Norme de semelle" value={profile.norm} options={[["unknown", "À déterminer"], ["alpine", "Alpine ISO 5355 A"], ["gripwalk", "GripWalk ISO 23223 A"], ["touring", "Randonnée ISO 9523"]]} onChange={(value) => update("norm", value)} />
                <NumberField label="Longueur de semelle" unit="mm" min={200} max={400} placeholder="305" value={profile.sole} onChange={(value) => update("sole", value)} />
                <NumberField label="DIN fourni par un atelier" unit="" min={0.5} max={20} value={profile.din} onChange={(value) => update("din", value)} />
              </>}
            </>}
          </div>
          <label className="checkbox-row">
            <input type="checkbox" checked={profile.boots} onChange={(event) => update("boots", event.target.checked)} />
            <span>Proposer aussi des {board ? "boots" : "chaussures"}<small>Modèles à essayer, hors budget de la sélection.</small></span>
          </label>
        </details>
        {error && <p role="alert" className="form-error">{error}</p>}
        <button className="button submit-button" type="submit" disabled={isSubmitting}>{isSubmitting ? "Sélection en cours…" : "Voir ma sélection"} <span aria-hidden="true">→</span></button>
      </form>
    </main> : <main className="site-shell results-layout" id="selection" tabIndex={-1}>
      <button className="button-link back-link" type="button" onClick={() => editProfile()}>← Modifier mon profil</button>
      <div className="results-heading"><h1>Votre sélection</h1><p>{disciplines[result.discipline]}{result.budget_minor != null && <> · Budget {euros(result.budget_minor)}</>}{result.target_length_cm != null && <> · Longueur indicative {result.target_length_cm.toLocaleString("fr-FR")} cm</>}</p></div>
      {error && <p role="alert" className="form-error">{error}</p>}
      {result.recommendations.length === 0 ? <div className="selection-fallback">
        <p>{result.message || "Aucune offre vérifiée pour ce profil."}</p>
        <div className="selection-fallback-actions">
          {result.mode === "duo" && <button className="button" disabled={isSubmitting} type="button" onClick={() => submit(undefined, "ski_only")}>
            {isSubmitting ? "Sélection en cours…" : board ? "Voir les planches seules" : "Voir les skis seuls"} <span aria-hidden="true">→</span>
          </button>}
          <button className="button button-outline" disabled={isSubmitting} type="button" onClick={() => editProfile("budget-cible")}>Ajuster le budget</button>
        </div>
      </div> : result.message && <p className="selection-note">{result.message}</p>}
      {result.recommendations.length > 0 && <section className="offers-section" aria-labelledby="offers-title">
        <div className="result-section-heading"><h2 id="offers-title">Offres vérifiées</h2><p>Hors livraison, montage et chaussures</p></div>
        {result.recommendations.map((item) => <SetupCard key={item.id} item={item} discipline={result.discipline} budgetMinor={result.budget_minor} saved={saved.includes(item.id)} onSave={() => save(item.id)} />)}
      </section>}
      {result.technical_options.length > 0 && <section className="technical-section" aria-labelledby="technical-title">
        <div className="result-section-heading"><h2 id="technical-title">Modèles à comparer</h2><p>Selon les caractéristiques fabricant</p></div>
        {result.technical_options.map((item) => <SetupCard key={item.id} item={item} discipline={result.discipline} budgetMinor={result.budget_minor} saved={saved.includes(item.id)} onSave={() => save(item.id)} />)}
      </section>}
      {profile.boots && <section className="boot-section" aria-labelledby="boots-title"><div className="result-section-heading"><h2 id="boots-title">{board ? "Boots" : "Chaussures"} à essayer</h2><p>Hors budget de la sélection</p></div>
        {result.boot_suggestions.length > 0 ? <div className="boot-grid">{result.boot_suggestions.map((boot) => <Link className="boot-card" key={boot.catalogue_url} href={boot.catalogue_url}><span className="product-brand">{boot.brand}</span><strong>{boot.name} ↗</strong><span>{boot.reason}</span></Link>)}</div> : <p>Aucun modèle documenté pour ce profil. Faites mesurer vos pieds et vérifier la compatibilité en magasin.</p>}
        {result.boot_suggestions.length > 0 && <p className="boot-note">Essayez les modèles pour vérifier le maintien du talon, le volume et la compatibilité avec vos fixations.</p>}
      </section>}
    </main>}
    <footer className="site-footer"><div className="site-shell"><span>sking.</span><p>Faites vérifier le montage et les réglages par un professionnel.</p><Link href="/catalogue">Catalogue ↗</Link></div></footer>
  </>;
}
