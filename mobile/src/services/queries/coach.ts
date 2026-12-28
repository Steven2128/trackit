import { useMutation } from "@tanstack/react-query";

import { api } from "../api";

export type CoachMessage = { role: "user" | "assistant"; content: string };

// Claude can think for a while: well above the client's default 15 s.
const COACH_TIMEOUT_MS = 120_000;

export function useCoachChat() {
  return useMutation({
    mutationFn: async (messages: CoachMessage[]) => {
      const res = await api.post<{ reply: string }>(
        "/coach/chat",
        { messages },
        { timeout: COACH_TIMEOUT_MS },
      );
      return res.data.reply;
    },
  });
}

export function coachErrorMessage(err: unknown): string {
  const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
  if (detail === "coach_not_configured") {
    return "El coach todavía no está activado en el servidor (falta la clave de Anthropic).";
  }
  if (detail === "coach_rate_limit") return "Demasiadas consultas seguidas. Prueba en un minuto.";
  return "No pude consultar al coach. Prueba de nuevo.";
}
