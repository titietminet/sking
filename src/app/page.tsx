"use client";

import { FormEvent, useEffect, useState } from "react";
import Link from "next/link";
import ProductImage from "./catalogue/product-image";

type Profile = { level: string; terrain: string; height: string; weight: string; boot: string; budget: string; norm: string; din: string; pace: string; adult: boolean };
type Equipment = { product_id: number; name: string; length_cm: number | null; brake_width_mm: number | null; price_minor: number; offer_url: string; checked_at: string; catalogue_url: string; image_url: string | null };
type Setup = { id: string; ski: Equipment; binding: Equipment | null; waist_mm: number; radius_m: number | null; total_price_minor: number; price_scope: "duo" | "ski_only"; score: number; reasons: string[]; warnings: string[]; checks: {label: string; status: "pass" | "pending"}[]; feedback_token?: string };
type RecommendationResponse = { target_length_cm: number; recommendations: Setup[]; mode: string; notice: string; message: string; learning: {active: boolean; feedback_count: number; minimum_feedback: number; message: string} };
const euros = (minor: number) => new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" }).format(minor / 100);

const ridingStyles = [
  { value: "piste", title: "Piste", detail: <>Virages sur neige<br />damée</> },
  { value: "all_mountain", title: "Polyvalent", detail: <>Un peu de piste,<br />un peu d’ailleurs</> },
  { value: "freeride", title: "Freeride", detail: <>Poudreuse et<br />grands espaces</> },
];

function Mountain({ entering }: { entering: boolean }) {
  return <div className={`mountain-scene ${entering ? "is-entering" : ""}`} aria-hidden="true" />;
}

export default function Home() {
  const [profile, setProfile] = useState<Profile>({ level: "intermédiaire", terrain: "all_mountain", height: "", weight: "", boot: "", budget: "900", norm: "unknown", din: "", pace: "equilibre", adult: false });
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
    if (!consent || !item.feedback_token || pendingFeedback.includes(item.id)) return;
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
    setError("");
    setIsSubmitting(true);
    try {
      const response = await fetch("/api/recommendations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          taille_cm: Number(profile.height),
          poids_kg: Number(profile.weight),
          adulte: profile.adult,
          niveau: ["débutant", "intermédiaire", "confirmé", "expert"].indexOf(profile.level) + 1,
          style: profile.terrain,
          budget: Number(profile.budget),
          rythme: profile.pace,
          norme_semelle: profile.norm,
          semelle_mm: profile.boot ? Number(profile.boot) : null,
          din: profile.din ? Number(profile.din) : null,
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error ?? result.detail ?? "Impossible de calculer les recommandations.");

      const data = result as RecommendationResponse;
      if (data.recommendations.length === 0) {
        setError(data.message);
        return;
      }

      setRecommendations(data.recommendations);
      setResult(data);
      setTargetLength(data.target_length_cm);
      setFeedback({});
      setSubmittedFeedback([]);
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
      <a className="wordmark" href="#home" onClick={(event) => { event.preventDefault(); setEntered(false); }}>sking.</a>
      <span className="top-note">LE BON MATÉRIEL. VOTRE TERRAIN.</span>
      <nav className="top-links" aria-label="Navigation principale">
        <Link href="/catalogue">Le catalogue</Link>
        <a href="#approche">Notre approche</a>
        <a href="#conseils">Conseils &amp; sécurité <span aria-hidden="true">↗</span></a>
      </nav>
    </header>

    {!entered ? <section className="hero" id="home">
      <div className="hero-copy" id="approche">
        <div className="eyebrow">LE MATCH PARFAIT, PAS LE HASARD.</div>
        <h1>À chaque skieur,<br />son bon duo.</h1>
        <p className="hero-intro">Des skis et des fixations choisis pour votre gabarit,<br className="desktop-break" /> votre terrain et votre façon de skier.</p>
        <Link className="catalogue-home-entry" href="/catalogue">Explorer les skis et fixations <span aria-hidden="true">↗</span></Link>
        <div className="hero-manifesto">
          <span className="eyebrow">LA MONTAGNE VOUS ATTEND.</span>
          <p>Moins d’hésitation.<br />Plus de sensations.</p>
          <span className="terrain-note">PISTE&nbsp; /&nbsp; ALL-MOUNTAIN&nbsp; /&nbsp; FREERIDE</span>
        </div>
        <div className="hero-steps"><span><b>01</b> Décrivez votre profil</span><span><b>02</b> Découvrez votre duo</span></div>
        <p className="hero-footnote">Une sélection expliquée, jamais une boîte noire.</p>
      </div>
      <form className="profile-card" onSubmit={submit}>
        <div className="card-heading">
          <span className="step-label">VOTRE PROFIL</span>
          <span className="card-step">01 / 02</span>
          <h2>On part de vous.</h2>
          <p>Quelques infos pour trouver votre équilibre.</p>
        </div>

        <section className="form-section">
          <h3>01&nbsp; Votre gabarit</h3>
          <div className="field-row">
            <label><span className="field-label">Poids</span><span className="metric-input"><input aria-label="Poids" type="number" min="40" max="150" placeholder="75" required value={profile.weight} onChange={(e) => update("weight", e.target.value)} /><i>kg</i></span></label>
            <label><span className="field-label">Taille</span><span className="metric-input"><input aria-label="Taille" type="number" min="140" max="210" placeholder="178" required value={profile.height} onChange={(e) => update("height", e.target.value)} /><i>cm</i></span></label>
          </div>
          <label className="consent-row"><input type="checkbox" required checked={profile.adult} onChange={(e) => update("adult", e.target.checked)} />J’ai 18 ans ou plus. Cette sélection concerne le ski alpin adulte.</label>
        </section>

        <fieldset className="form-section style-section">
          <legend>02&nbsp; Votre style de ski</legend>
          <p className="section-description">Le terrain sur lequel vous aimez passer la journée.</p>
          <div className="style-grid">
            {ridingStyles.map((style) => <button className={`style-card ${profile.terrain === style.value ? "selected" : ""}`} type="button" key={style.value} aria-pressed={profile.terrain === style.value} onClick={() => update("terrain", style.value)}>
              <img src={profile.terrain === style.value ? "/assets/style-selected.svg" : "/assets/style-unselected.svg"} alt="" />
              <strong>{style.title}</strong>
              <span>{style.detail}</span>
            </button>)}
          </div>
        </fieldset>

        <fieldset className="form-section level-section">
          <legend>03&nbsp; Votre niveau</legend>
          <div className="level-picker" role="group" aria-label="Votre niveau de ski">
            {[{ value: "débutant", label: "Débutant" }, { value: "intermédiaire", label: "Intermédiaire" }, { value: "confirmé", label: "Confirmé" }, {value: "expert", label: "Expert"}].map(({ value, label }) => <button type="button" key={value} className={profile.level === value ? "active" : ""} aria-pressed={profile.level === value} onClick={() => update("level", value)}>{label}</button>)}
          </div>
          <label className="select-field">Votre rythme<select value={profile.pace} onChange={(e) => update("pace", e.target.value)}><option value="tranquille">Tranquille, priorité à la maniabilité</option><option value="equilibre">Équilibré</option><option value="sportif">Sportif, priorité à la stabilité</option></select></label>
        </fieldset>

        <div className="detail-fields">
          <label className="budget-field" htmlFor="budget"><span className="field-label">Budget max. <span className="optional">HORS MONTAGE ET LIVRAISON</span></span><span className="budget-input"><span>€</span><input id="budget" type="number" min="100" max="10000" step="1" required value={profile.budget} onChange={(e) => update("budget", e.target.value)} /></span></label>
          <label className="boot-field" htmlFor="boot"><span className="field-label">Longueur de semelle</span><span className="metric-input compact"><input id="boot" type="number" min="200" max="400" placeholder="305" value={profile.boot} onChange={(e) => update("boot", e.target.value)} /><i>mm</i></span></label>
        </div>
        <div className="detail-fields"><label className="select-field">Norme des chaussures<select aria-label="Norme des chaussures" value={profile.norm} onChange={(e) => update("norm", e.target.value)}><option value="unknown">Je ne sais pas / ski seul</option><option value="alpine">Alpine adulte — ISO 5355 A</option><option value="gripwalk">GripWalk adulte — ISO 23223 A</option><option value="touring">Randonnée — ISO 9523</option></select></label><label className="select-field">DIN fourni par votre atelier<input aria-label="DIN fourni par votre atelier" type="number" min="0.5" max="20" step="0.5" placeholder="Si connu" value={profile.din} onChange={(e) => update("din", e.target.value)} /></label></div>
        <p className="fitment-note">La longueur en mm est marquée sur la coque, elle diffère de la pointure. Sans norme ou longueur, seuls des skis sont proposés. Le DIN et le montage restent à valider avec vos chaussures en atelier.</p>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button type="submit" className="submit-button" disabled={isSubmitting}><span>{isSubmitting ? "Sélection en cours…" : "Trouver ma sélection"}</span><span className="button-arrow" aria-hidden="true">→</span></button>
        <p className="privacy-note">Sans inscription · Le profil n’est conservé que si vous envoyez volontairement un avis sur une proposition.</p>
      </form>
    </section> : <section className="results" aria-live="polite">
      <div className="results-heading"><button className="back-link" onClick={() => setEntered(false)}>← <span>MODIFIER MON PROFIL</span></button>
        <div className="result-title"><div className="eyebrow"><span className="eyebrow-line" /> VOTRE PRÉSÉLECTION</div><h1>Des choix<br /><em>qui s’expliquent.</em></h1><p>Repère indicatif de longueur : <strong>{targetLength} cm</strong>. Budget {result?.mode === "duo" ? "skis + fixation" : "ski seul"} : <strong>{Number(profile.budget).toLocaleString("fr-FR")} €.</strong></p><p className="model-note">{result?.notice}</p><p className="model-note">{result?.learning.message}</p></div>
        <div className="price-guide"><span>CLASSEMENT PAR ADÉQUATION AU PROFIL</span><p>Les critères non documentés ne sont pas supposés compatibles. Un prix supérieur ne garantit pas un meilleur choix.</p></div>
        <label className="consent-row learning-consent"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />J’accepte d’enregistrer les critères techniques des propositions que j’évalue, sans coordonnées, pour améliorer le classement. Donner un avis reste facultatif.</label>
      </div>
      <div className="setup-rail" aria-label="Les recommandations" tabIndex={0}>
        {recommendations.map((item, index) => <article className="setup-card is-selected" id={`setup-${index}`} key={item.id}>
          <div className="setup-card-left"><span className="setup-number">0{index + 1} / 0{recommendations.length} · PRÉSÉLECTION</span><span className="setup-category">{item.binding ? "SKIS + FIXATION" : "SKI SEUL"}</span><h2><Link href={item.ski.catalogue_url}>{item.ski.name}</Link></h2><div className="specs"><span>{item.waist_mm} mm au patin</span><span>·</span><span>{item.ski.length_cm} cm</span></div><ul className="setup-reasons">{item.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul></div>
          <div className="recommendation-image"><ProductImage src={item.ski.image_url ?? undefined} name={item.ski.name} kind="ski" /></div>
          <div className="setup-card-right"><div className="binding-label">{item.binding ? "FIXATION PRÉSÉLECTIONNÉE" : "CHAUSSURES À RENSEIGNER"}</div>{item.binding ? <><h3><Link href={item.binding.catalogue_url}>{item.binding.name}</Link></h3><p>Frein {item.binding.brake_width_mm} mm</p></> : <p>Complétez la norme et la longueur de semelle pour rechercher un duo.</p>}
            <div className="price-block"><span>{item.binding ? "SKIS + FIXATION" : "PRIX DU SKI SEUL"}</span><strong>{euros(item.total_price_minor)}</strong></div>
            <p>Hors montage et livraison. Stocks à confirmer chez le vendeur.</p>
            <a className="offer-link" href={item.ski.offer_url} target="_blank" rel="noopener noreferrer">Offre ski : {euros(item.ski.price_minor)} ↗</a>{item.binding && <a className="offer-link" href={item.binding.offer_url} target="_blank" rel="noopener noreferrer">Offre fixation : {euros(item.binding.price_minor)} ↗</a>}
            <button className={`save-button ${saved.includes(item.id) ? "saved" : ""}`} onClick={() => save(item.id)}>{saved.includes(item.id) ? "✓  GARDÉ SUR CET APPAREIL" : "GARDER CETTE SÉLECTION"}</button>
          </div>
          <div className="setup-validation"><details><summary>Critères vérifiés et points à confirmer</summary><ul>{item.checks.map((check) => <li key={check.label}>{check.status === "pass" ? "✓" : "À confirmer :"} {check.label}</li>)}</ul></details><ul className="setup-warnings">{item.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
            <div className="feedback-buttons"><span>Cette proposition vous semble-t-elle adaptée ?</span><button disabled={!consent || submittedFeedback.includes(item.id) || pendingFeedback.includes(item.id)} onClick={() => sendFeedback(item, 1)}>Oui, utile</button><button disabled={!consent || submittedFeedback.includes(item.id) || pendingFeedback.includes(item.id)} onClick={() => sendFeedback(item, 0)}>Peu adaptée</button></div>{feedback[item.id] && <p className="feedback-message" role="status">{feedback[item.id]}</p>}
          </div>
        </article>)}
      </div><div className="rail-footer"><span>{recommendations.length} PROPOSITION{recommendations.length > 1 ? "S" : ""} DOCUMENTÉE{recommendations.length > 1 ? "S" : ""}.</span><span>FAITES DÉFILER <b>↓</b></span></div>
    </section>}
    <footer className="site-footer" id="conseils"><span>© 2026 sking.&nbsp; Pensé pour vos prochains virages.</span><span>Le conseil digital, l’expertise en magasin.</span></footer>
  </main>;
}
