import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../api";
import { accountsQueryKey } from "./accounts";
import { budgetsQueryKey } from "./budgets";
import { dashboardQueryKey } from "./dashboard";
import { planQueryKey } from "./plan";

/** GET /cashflow/position — how much of today's money is really free,
 *  window by window until the payday after next (backend
 *  services/cash_position.py). */
export type PositionStatus = "confirmed" | "provisional" | "indeterminate";

export type PositionLine = {
  name: string;
  amount: string; // still owed
  estimated: boolean;
  due: string | null; // YYYY-MM-DD
  total: string; // what the due date asks for; paid = total − amount
  ref: string | null; // "planned:<id>:<due>" | "debt:<id>:<due>"
  shared_pct: number | null; // part someone else pays back after
  // Someone else's money kept for this payment: amount + held is what
  // leaves on the due date. Not part of the sums.
  held?: string | null;
  // A bill that varies whose amount for this due date isn't typed yet:
  // total is the last known one, reserved meanwhile.
  needs_amount?: boolean;
};

export type PositionWindow = {
  start: string;
  end: string | null;
  income: string;
  income_names: string[];
  obligations: PositionLine[];
  essentials: string;
  balance_after: string;
};

/** The free money spread over the days until the next payday (backend
 *  services/daily_allowance.py). */
export type DailyAllowance = {
  next_payday: string; // YYYY-MM-DD
  days_left: number; // today counts
  per_day: string; // 0 = no room for treats
  spent_today: string; // treats only, the user's own part
  left_today: string; // negative = over today's share
  over: boolean;
};

export type CashPosition = {
  status: PositionStatus;
  today: string;
  horizon_end: string;
  pay_due_on_payday: boolean;
  balance: string;
  held_for_others: string;
  own: string;
  due_before_next_income: string;
  essentials_until_next_income: string;
  reserve_for_later: string;
  free: string;
  spendable_now: string;
  windows: PositionWindow[];
  deficit: { window_start: string; amount: string; obligations: string[] } | null;
  // Still to pay this month after the horizon (rent on the 24th): listed
  // until paid, not counted in free.
  later?: PositionLine[];
  allowance?: DailyAllowance | null;
  missing: string[];
  estimated: string[];
  late_incomes: string[];
  overdue: string[];
  no_plan: string[];
  notes: string[];
};

export const cashPositionQueryKey = ["cash-position"] as const;

export function useCashPosition() {
  return useQuery({
    queryKey: cashPositionQueryKey,
    queryFn: async () => (await api.get<CashPosition>("/cashflow/position")).data,
  });
}

/** What a line's ref points at, or null when it can't be paid from here
 *  (no due date yet). */
export function parseRef(
  ref: string | null,
): { kind: "planned" | "debt"; id: string; due: string } | null {
  if (!ref) return null;
  const [kind, id, due] = ref.split(":");
  if ((kind !== "planned" && kind !== "debt") || !id || !due) return null;
  return { kind, id, due };
}

export type ObligationPaymentPayload = {
  planned_payment_id?: string;
  debt_id?: string;
  due_date: string;
  amount: string;
  paid_on?: string;
  from_cash: boolean;
  use_held?: boolean; // the money held for it leaves with this payment
};

export type ObligationPayment = {
  id: string;
  planned_payment_id: string | null;
  debt_id: string | null;
  due_date: string;
  amount: string;
  paid_on: string;
  transaction_id: string | null;
  created_at: string;
};

const obligationPaymentsQueryKey = ["obligation-payments"] as const;

/** Payments recorded toward one due date (what the line's ref points at). */
export function useObligationPayments(ref: string | null) {
  const target = parseRef(ref);
  return useQuery({
    queryKey: [...obligationPaymentsQueryKey, ref],
    enabled: target !== null,
    queryFn: async () => {
      const rows = (
        await api.get<ObligationPayment[]>("/obligation-payments", {
          params: { since: target!.due },
        })
      ).data;
      return rows.filter(
        (r) =>
          r.due_date === target!.due &&
          (target!.kind === "planned" ? r.planned_payment_id : r.debt_id) === target!.id,
      );
    },
  });
}

function useInvalidateAfterPayment() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: cashPositionQueryKey });
    qc.invalidateQueries({ queryKey: obligationPaymentsQueryKey });
    // Paid in cash logs a cash expense: balances and lists move too.
    qc.invalidateQueries({ queryKey: accountsQueryKey });
    qc.invalidateQueries({ queryKey: ["transactions"] });
    qc.invalidateQueries({ queryKey: budgetsQueryKey });
    qc.invalidateQueries({ queryKey: dashboardQueryKey });
  };
}

export function useRecordObligationPayment() {
  const invalidate = useInvalidateAfterPayment();
  return useMutation({
    mutationFn: async (payload: ObligationPaymentPayload) => {
      await api.post("/obligation-payments", payload);
    },
    onSuccess: invalidate,
  });
}

/** Undo a recorded payment; a cash one also takes its cash expense back. */
export function useUndoObligationPayment() {
  const invalidate = useInvalidateAfterPayment();
  return useMutation({
    mutationFn: async (id: string) => {
      await api.delete(`/obligation-payments/${id}`);
    },
    onSuccess: invalidate,
  });
}

/** Type how much one due date asks for (PUT /obligation-amounts). */
export function useSetObligationAmount() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { ref: string; amount: number }) => {
      const target = parseRef(vars.ref);
      if (!target) throw new Error("Este pago no tiene fecha.");
      await api.put("/obligation-amounts", {
        ...(target.kind === "planned"
          ? { planned_payment_id: target.id }
          : { debt_id: target.id }),
        due_date: target.due,
        amount: vars.amount.toString(),
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: cashPositionQueryKey });
      // A varying bill's typed amount also becomes its amount in the plan.
      qc.invalidateQueries({ queryKey: planQueryKey });
    },
  });
}

/** API names repeat the due date ("Arriendo (24/10)"); screens show it apart. */
export function plainName(name: string): string {
  return name.replace(/\s*\(\d{1,2}\/\d{1,2}\)$/, "");
}
