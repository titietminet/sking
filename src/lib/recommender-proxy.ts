export async function proxyRecommendation(request: Request, endpoint: "recommendations" | "feedback") {
  let body: unknown;
  try { body = await request.json(); }
  catch { return Response.json({ error: "Le formulaire envoyé est invalide." }, { status: 400 }); }
  try {
    const apiUrl = process.env.RECOMMENDER_API_URL ?? "http://127.0.0.1:8000";
    const response = await fetch(`${apiUrl}/${endpoint}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body), cache: "no-store", signal: AbortSignal.timeout(15000),
    });
    const result = await response.json();
    if (!response.ok) return Response.json({ error: typeof result.detail === "string" ? result.detail
      : "Vérifiez le profil : sélection adulte, taille de 140 à 210 cm, poids de 40 à 150 kg et champs de chaussures valides." }, { status: response.status });
    return Response.json(result);
  } catch {
    return Response.json({ error: "La sélection est momentanément indisponible. Réessayez dans quelques instants." }, { status: 503 });
  }
}
