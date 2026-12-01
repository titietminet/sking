"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import ProductImage from "./catalogue/product-image";

type Mode = "duo" | "ski_only";
type Profile = { level: string; terrain: string; height: string; weight: string; boot: string; budget: string; norm: string; din: string; pace: string; priority: string; mode: Mode };
type Equipment = { product_id: number; name: string; length_cm: number | null; brake_width_mm: number | null; price_minor: number | null; offer_url: string; checked_at: string; catalogue_url: string; image_url: string | null };
type Tier = "budget" | "upgrade" | "value";
const tierLabels: Record<Tier, string> = { budget: "Dans le budget", upgrade: "Pour aller plus loin", value: "Meilleur rapport qualité-prix" };
type PackAlternative = { binding_name: string; price_minor: number; offer_url: string; length_cm: number; compatibility_checked: boolean };
type Setup = { tradeoffs?: string[]; pack_alternative?: PackAlternative | null; tier: Tier; budget_delta_minor: number | null; below_budget_target?: boolean; shoe_check_pending: boolean; comparison_delta_minor: number; comparison: string[]; id: string; ski: Equipment; binding: Equipment | null; waist_mm: number; radius_m: number | null; total_price_minor: number; price_scope: "duo" | "pack" | "ski_only"; score: number; reasons: string[]; warnings: string[]; checks: {label: string; status: "pass" | "pending"}[]; feedback_token?: string };
type RecommendationResponse = { upgrade_limit_minor: number; target_length_cm: number; recommendations: Setup[]; mode: Mode; budget_minor: number | null; notice: string; message: string; learning: {active: boolean; feedback_count: number; minimum_feedback: number; message: string} };
const euros = (minor: number) => new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" }).format(minor / 100);

function setupLabel(item: Setup) {
  if (item.tier !== "budget") return tierLabels[item.tier];
  if (item.budget_delta_minor == null) return "Notre choix";
  return item.below_budget_target ? "Choix sous la cible" : "Proche du budget";
}

const ridingStyles = [
  { value: "piste", title: "Piste", detail: <>Virages sur neige<br />damée</> },
  { value: "all_mountain", title: "Polyvalent", detail: <>Un peu de piste,<br />un peu d’ailleurs</> },
  { value: "freeride", title: "Freeride", detail: <>Poudreuse et<br />grands espaces</> },
];
const terrainPriorities: Record<string, { label: string; choices: [string, string][] }> = {
  piste: { label: "Vos virages", choices: [["virages_courts", "Virages courts"], ["grandes_courbes", "Grandes courbes"]] },
  all_mountain: { label: "Votre terrain préféré", choices: [["piste", "Surtout sur piste"], ["neige_souple", "Surtout en neige souple"]] },
  freeride: { label: "Votre neige préférée", choices: [["neige_variable", "Neige variable"], ["neige_profonde", "Poudreuse profonde"]] },
};

function Mountain({ entering }: { entering: boolean }) {
  return <div className={`mountain-scene ${entering ? "is-entering" : ""}`} aria-hidden="true" />;
}

export default function Home() {
  const [profile, setProfile] = useState<Profile>({ level: "intermédiaire", terrain: "all_mountain", height: "", weight: "", boot: "", budget: "", norm: "unknown", din: "", pace: "equilibre", priority: "equilibre", mode: "duo" });
  const [entered, setEntered] = useState(false);
  const [recommendations, setRecommendations] = useState<Setup[]>([]);
  const [targetLength, setTargetLength] = useState<number | null>(null);
  const [saved, setSaved] = useState<string[]>([]);
  const [result, setResult] = useState<RecommendationResponse | null>(null);
  const [consent, setConsent] = useState(false);
  const [feedback, setFeedback] = useState<Record<string, string>>({});
  const [pendingFeedback, setPendingFeedback] = useState<string[]>([]);
  const [submittedFeedback, setSubmittedFeedback] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [canTrySkis, setCanTrySkis] = useState(false);
  const focusTarget = useRef<string | null>(null);

  useEffect(() => {
    if (!focusTarget.current) return;
    const target = document.getElementById(focusTarget.current);
    target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: "start" });
    focusTarget.current = null;
  }, [entered]);

  function editProfile() {
    if (entered) {
      focusTarget.current = "profil";
      setEntered(false);
    } else {
      document.getElementById("profil")?.scrollIntoView({ block: "start" });
      document.getElementById("profil")?.focus({ preventScroll: true });
    }
  }

  useEffect(() => {
    try { const stored = JSON.parse(localStorage.getItem("sking-saved") ?? "[]"); if (Array.isArray(stored)) setSaved(stored.filter((id): id is string => typeof id === "string").slice(-100)); } catch { /* Storage is optional. */ }
  }, []);

  function save(id: string) {
    const next = saved.includes(id) ? saved.filter((value) => value !== id) : [...saved, id].slice(-100);
    setSaved(next);
    try { localStorage.setItem("sking-saved", JSON.stringify(next)); } catch { /* Storage is optional. */ }
  }
  function update<K extends keyof Profile>(field: K, value: Profile[K]) { setProfile((current) => ({ ...current, [field]: value })); }
  async function sendFeedback(item: Setup, rating: 0 | 1) {
    if (!item.feedback_token || pendingFeedback.includes(item.id)) return;
    if (!consent) {
      const disclosure = document.querySelector<HTMLDetailsElement>(".feedback-consent");
      if (disclosure) disclosure.open = true;
      disclosure?.querySelector("input")?.focus();
      return;
    }
    setPendingFeedback((current) => [...current, item.id]);
    try {
      const response = await fetch("/api/feedback", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ token: item.feedback_token, rating, consent: true }) });
      const body = await response.json();
      if (!response.ok) throw new Error(body.error ?? "L’avis n’a pas pu être enregistré.");
      setFeedback((current) => ({...current, [item.id]: "Merci, votre avis est enregistré."}));
      setSubmittedFeedback((current) => [...current, item.id]);
    } catch (error) { setFeedback((current) => ({...current, [item.id]: error instanceof Error ? error.message : "Avis indisponible."})); }
    finally { setPendingFeedback((current) => current.filter((id) => id !== item.id)); }
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const skiOnly = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "ski-only";
    const mode = skiOnly ? "ski_only" : profile.mode;
    if (skiOnly) update("mode", mode);
    setCanTrySkis(false);
    setError("");
    setIsSubmitting(true);
    try {
      const response = await fetch("/api/recommendations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          taille_cm: Number(profile.height),
          poids_kg: Number(profile.weight),
          mode,
          niveau: ["débutant", "intermédiaire", "confirmé", "expert"].indexOf(profile.level) + 1,
          style: profile.terrain,
          budget: profile.budget ? Number(profile.budget) : null,
          rythme: profile.pace,
          priorite: profile.priority,
          norme_semelle: mode === "duo" ? profile.norm : "unknown",
          semelle_mm: mode === "duo" && profile.boot ? Number(profile.boot) : null,
          din: mode === "duo" && profile.din ? Number(profile.din) : null,
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error ?? result.detail ?? "Impossible de calculer les recommandations.");

      const data = result as RecommendationResponse;
      if (data.recommendations.length === 0) {
        setError(data.message);
        setCanTrySkis(data.mode === "duo");
        return;
      }

      setRecommendations(data.recommendations);
      setResult(data);
      setTargetLength(data.target_length_cm);
      setFeedback({});
      setSubmittedFeedback([]);
      focusTarget.current = "selection";
      setEntered(true);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Une erreur inattendue empêche le calcul.");
    } finally {
      setIsSubmitting(false);
    }
  }

  return <main className={entered ? "app results-mode" : "app"}>
    <Mountain entering={entered} />
    <header className="topbar">
      <Link className="wordmark" href="/" aria-label="sking, accueil" onClick={entered ? (event) => { event.preventDefault(); editProfile(); } : undefined}>sking.</Link>
      <nav className="top-links" aria-label="Navigation principale">
        <Link href="/catalogue">Le catalogue</Link>
        <button type="button" onClick={editProfile}>{entered ? "Modifier mon profil" : "Trouver mes skis"}</button>
        <a href="#conseils">Conseils &amp; sécurité <span aria-hidden="true">↗</span></a>
      </nav>
    </header>

    {!entered ? <section className="hero" id="home">
      <div className="hero-copy" id="approche">
        <div className="eyebrow">SKI ALPIN</div>
        <h1>Le bon équipement<br />pour vos descentes.</h1>
        <p className="hero-intro">Comparez les skis et fixations qui correspondent à votre terrain, votre niveau et votre budget.</p>
        <Link className="catalogue-home-entry" href="/catalogue">Explorer le catalogue <span aria-hidden="true">↗</span></Link>
      </div>
      <form className="profile-card" id="profil" tabIndex={-1} onSubmit={submit}>
        <div className="card-heading">
          <h2>Votre profil de skieur</h2>
          <p className="section-description">Pour les skieurs adultes</p>
        </div>

        <section className="form-section">
          <h3>Votre gabarit</h3>
          <div className="field-row">
            <label><span className="field-label">Poids</span><span className="metric-input"><input aria-label="Poids" type="number" min="40" max="150" placeholder="75" required value={profile.weight} onChange={(e) => update("weight", e.target.value)} /><i>kg</i></span></label>
            <label><span className="field-label">Taille</span><span className="metric-input"><input aria-label="Taille" type="number" min="140" max="210" placeholder="178" required value={profile.height} onChange={(e) => update("height", e.target.value)} /><i>cm</i></span></label>
          </div>
        </section>

        <fieldset className="form-section style-section">
          <legend>Votre terrain</legend>
          <p className="section-description">Le terrain sur lequel vous aimez passer la journée.</p>
          <div className="style-grid">
            {ridingStyles.map((style) => <button className={`style-card ${profile.terrain === style.value ? "selected" : ""}`} type="button" key={style.value} aria-pressed={profile.terrain === style.value} onClick={() => {
              setProfile((current) => current.terrain === style.value ? current : { ...current, terrain: style.value, priority: "equilibre" });
            }}>
              <img src={profile.terrain === style.value ? "/assets/style-selected.svg" : "/assets/style-unselected.svg"} alt="" />
              <strong>{style.title}</strong>
              <span>{style.detail}</span>
            </button>)}
          </div>
          <label className="select-field">
            <span>{terrainPriorities[profile.terrain].label} <span className="optional">FACULTATIF</span></span>
            <select value={profile.priority} onChange={(e) => update("priority", e.target.value)}>
              <option value="equilibre">Sans préférence</option>
              {terrainPriorities[profile.terrain].choices.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
        </fieldset>

        <fieldset className="form-section level-section">
          <legend>Votre niveau</legend>
          <div className="level-picker" role="group" aria-label="Votre niveau de ski">
            {[{ value: "débutant", label: "Débutant" }, { value: "intermédiaire", label: "Intermédiaire" }, { value: "confirmé", label: "Confirmé" }, {value: "expert", label: "Expert"}].map(({ value, label }) => <button type="button" key={value} className={profile.level === value ? "active" : ""} aria-pressed={profile.level === value} onClick={() => update("level", value)}>{label}</button>)}
          </div>
          <label className="select-field"><span>Votre rythme <span className="optional">FACULTATIF</span></span><select value={profile.pace} onChange={(e) => update("pace", e.target.value)}><option value="equilibre">Équilibré (par défaut)</option><option value="tranquille">Tranquille, priorité à la maniabilité</option><option value="sportif">Sportif, priorité à la stabilité</option></select></label>
        </fieldset>

        <fieldset className="form-section">
          <legend>Que cherchez-vous ?</legend>
          <div className="level-picker equipment-picker">
            <button type="button" aria-pressed={profile.mode === "duo"} className={profile.mode === "duo" ? "active" : ""} onClick={() => { update("mode", "duo"); setCanTrySkis(false); setError(""); }}>Skis + fixations</button>
            <button type="button" aria-pressed={profile.mode === "ski_only"} className={profile.mode === "ski_only" ? "active" : ""} onClick={() => { update("mode", "ski_only"); setCanTrySkis(false); setError(""); }}>Skis seuls</button>
          </div>
        </fieldset>

        <label className="budget-field" htmlFor="budget">
          <span className="field-label">Budget cible <span className="optional">FACULTATIF</span></span>
          <span className="budget-input"><span>€</span><input id="budget" type="number" min="100" max="10000" step="1" placeholder="500" value={profile.budget} onChange={(e) => update("budget", e.target.value)} /></span>
        </label>
        <p className="fitment-note">Hors montage et livraison. Une alternative peut dépasser le budget de 10 %, dans la limite de 100 €.</p>
        {profile.mode === "duo" && <details className="boot-options" onInvalidCapture={(event) => { event.currentTarget.open = true; }}>
          <summary>Préciser mes chaussures <span className="optional">FACULTATIF</span></summary>
          <div className="detail-fields">
            <label className="select-field">Norme des chaussures
              <select value={profile.norm} onChange={(e) => update("norm", e.target.value)}>
                <option value="unknown">Je ne sais pas</option>
                <option value="alpine">Alpine adulte — ISO 5355 A</option>
                <option value="gripwalk">GripWalk adulte — ISO 23223 A</option>
                <option value="touring">Randonnée — ISO 9523</option>
              </select>
            </label>
            <label className="select-field">Longueur de semelle (mm)
              <input type="number" min="200" max="400" placeholder="305" value={profile.boot} onChange={(e) => update("boot", e.target.value)} />
            </label>
            <label className="select-field">DIN fourni par votre atelier
              <input type="number" min="0.5" max="20" step="any" placeholder="Si connu" value={profile.din} onChange={(e) => update("din", e.target.value)} />
            </label>
          </div>
          <p className="fitment-note">La longueur de semelle est inscrite sur la coque de la chaussure, en millimètres.</p>
        </details>}
        {error && <p className="form-error" role="alert">{error}</p>}
        <button type="submit" className="submit-button" disabled={isSubmitting}><span>{isSubmitting ? "Sélection en cours…" : "Trouver ma sélection"}</span><span className="button-arrow" aria-hidden="true">→</span></button>
        {canTrySkis && <button type="submit" value="ski-only" className="secondary-submit" disabled={isSubmitting}>Voir les skis seuls</button>}
        <p className="privacy-note">Sans inscription · Le profil n’est conservé que si vous envoyez volontairement un avis sur une proposition.</p>
      </form>
    </section> : <section className="results" id="selection" aria-labelledby="selection-title" tabIndex={-1}>
      <div className="results-heading">
        <button className="back-link" onClick={editProfile}>← Modifier mon profil</button>
        <div className="result-title"><h1 id="selection-title">Votre sélection</h1>
          <p>{result?.mode === "duo" ? "Skis + fixations" : "Skis seuls"}{result?.budget_minor != null && <> · Budget cible <strong>{euros(result.budget_minor)}</strong></>} · Longueur indicative <strong>{targetLength} cm</strong></p>
        </div>
        <nav className="tier-nav" aria-label="Comparer les options">
          {(["budget", "upgrade", "value"] as const).map((tier) => {
            if (tier === "upgrade" && result?.budget_minor == null) return null;
            const item = recommendations.find((option) => option.tier === tier);
            return item ? <a href={`#choix-${tier}`} key={tier}><span>{setupLabel(item)}</span><strong>{euros(item.total_price_minor)} ↓</strong></a>
              : <div key={tier}><span>{tierLabels[tier]}</span><small>{tier === "upgrade" ? "Aucun gain net dans le supplément prévu" : "Aucune alternative moins chère et d’adéquation proche"}</small></div>;
          })}
        </nav>
      </div>
      <div className="setup-rail">
        {recommendations.map((item) => <article className="setup-card is-selected" id={`choix-${item.tier}`} key={item.id}>
          <div className="setup-card-left"><span className={`setup-category tier-${item.tier}`}>{setupLabel(item)}</span>
            <h2><Link href={item.ski.catalogue_url} target="_blank" rel="noopener noreferrer">{item.ski.name} ↗</Link></h2>
            <div className="recommendation-explanation">
              <ul className="setup-reasons">
                {(item.tier === "budget" ? item.reasons.slice(0, 3) : [...item.comparison.slice(0, 2), ...item.reasons].slice(0, 3)).map((reason) => <li key={reason}>{reason}</li>)}
                {item.tradeoffs?.[0] && <li className="recommendation-tradeoffs"><strong>À prévoir</strong> · {item.tradeoffs[0]}</li>}
              </ul>
            </div>
          </div>
          <div className="recommendation-image"><ProductImage src={item.ski.image_url ?? undefined} name={item.ski.name} kind="ski" /></div>
          <div className="setup-card-right">
            <div className="binding-label">{item.price_scope === "pack" ? "Fixation incluse" : item.binding ? "Fixation présélectionnée" : "Ski seul"}</div>
            {item.binding && <><h3><Link href={item.binding.catalogue_url} target="_blank" rel="noopener noreferrer">{item.binding.name} ↗</Link></h3>{item.shoe_check_pending && <p>Chaussures à vérifier en atelier.</p>}</>}
            <div className="price-block"><strong>{euros(item.total_price_minor)}</strong>
              {item.budget_delta_minor != null && <p>{item.budget_delta_minor === 0 ? "Au budget exact" : `${euros(Math.abs(item.budget_delta_minor))} ${item.budget_delta_minor > 0 ? "au-dessus" : "sous le budget cible"}`}</p>}
              {item.comparison_delta_minor !== 0 && <p>{euros(Math.abs(item.comparison_delta_minor))} {item.comparison_delta_minor > 0 ? "de plus" : "d’économie"} par rapport au choix principal</p>}
            </div>
            <p>{item.price_scope === "pack" ? "Fixation comprise. Vérifiez le montage et la livraison avec le vendeur." : "Hors montage et livraison. Stocks à confirmer chez le vendeur."}</p>
            <a className="offer-link" href={item.ski.offer_url} target="_blank" rel="noopener noreferrer">{item.price_scope === "pack" ? "Offre pack" : "Offre ski"} : {euros(item.ski.price_minor ?? item.total_price_minor)} ↗</a>{item.binding?.price_minor != null && <a className="offer-link" href={item.binding.offer_url} target="_blank" rel="noopener noreferrer">Offre fixation : {euros(item.binding.price_minor)} ↗</a>}
            <button className={`save-button ${saved.includes(item.id) ? "saved" : ""}`} onClick={() => save(item.id)}>{saved.includes(item.id) ? "✓  GARDÉ SUR CET APPAREIL" : "GARDER CETTE SÉLECTION"}</button>
          </div>
          {item.pack_alternative && <aside className="pack-alternative">
            <h3>Le même ski en pack</h3>
            <p>{item.pack_alternative.length_cm} cm avec {item.pack_alternative.binding_name} à <strong>{euros(item.pack_alternative.price_minor)}</strong>.
              {item.price_scope === "duo" && item.pack_alternative.price_minor !== item.total_price_minor && <> Soit {euros(Math.abs(item.pack_alternative.price_minor - item.total_price_minor))} {item.pack_alternative.price_minor < item.total_price_minor ? "de moins" : "de plus"} que ce duo.</>}
            </p>
            <p>Si vous découvrez le matériel, privilégiez le pack fabricant une fois vos chaussures vérifiées. {item.pack_alternative.compatibility_checked ? "Demandez au vendeur si le montage est compris." : "Faites vérifier vos chaussures en atelier et demandez si le montage est compris."}</p>
            <a href={item.pack_alternative.offer_url} target="_blank" rel="noopener noreferrer">Consulter le pack fabricant ↗</a>
          </aside>}
          <div className="setup-validation"><details><summary>Détails techniques</summary>
            <p>{item.ski.length_cm} cm · Patin {item.waist_mm} mm{item.radius_m != null && <> · Rayon {item.radius_m} m</>}</p>
            <ul>{item.checks.map((check) => <li key={check.label}>{check.status === "pass" ? "✓" : "À confirmer :"} {check.label}</li>)}</ul>
            {item.warnings.length > 0 && <ul className="setup-warnings">{item.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>}
          </details>
            <div className="feedback-buttons"><span>Cette proposition vous semble-t-elle adaptée ?</span><button disabled={submittedFeedback.includes(item.id) || pendingFeedback.includes(item.id)} onClick={() => sendFeedback(item, 1)}>Oui, utile</button><button disabled={submittedFeedback.includes(item.id) || pendingFeedback.includes(item.id)} onClick={() => sendFeedback(item, 0)}>Peu adaptée</button></div>{feedback[item.id] && <p className="feedback-message" role="status">{feedback[item.id]}</p>}
          </div>
        </article>)}
      </div>
      <details className="feedback-consent"><summary>Participer à l’amélioration des suggestions</summary>
        <label className="consent-row"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />J’accepte d’enregistrer les critères techniques des propositions que j’évalue, sans coordonnées.</label>
      </details>
    </section>}
    <footer className="site-footer" id="conseils"><div><strong>Montage et réglage</strong><p>Présentez vos chaussures et la référence du matériel à un atelier pour vérifier le montage, le frein et le déclenchement.</p></div><Link href="/catalogue">Explorer le catalogue ↗</Link></footer>
  </main>;
}
