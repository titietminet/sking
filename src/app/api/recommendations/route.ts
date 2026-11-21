import { proxyRecommendation } from "@/lib/recommender-proxy";
export async function POST(request: Request) { return proxyRecommendation(request, "recommendations"); }
