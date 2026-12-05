import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { spendableCategories, type CategoryDef } from "../../utils/categories";

import { api } from "../api";
import { accountsQueryKey } from "./accounts";
import { budgetsQueryKey } from "./budgets";
import { dashboardQueryKey } from "./dashboard";
import { debtsQueryKey } from "./debts";

export type TransactionType = "debit" | "credit";

// One person's part of a debit split with several people.
export type TransactionShare = { contact_id: string; amount: string };

export type TransactionOut = {
  id: string;
  amount: string;
  merchant: string | null;
  category: string | null;
  transaction_type: TransactionType;
  currency: string;
  card_last_digits: string | null;
  occurred_at: string;
  note: string | null;
  debt_id: string | null;
  // Account the money moved in; "cash" = typed in by the user (editable amount).
  source: string | null;
  // Part of a debit someone else covers; spending counts amount - this.
  shared_amount: string | null;
  // Who it's shared with / paid back by. source "contact" = they paid it.
  contact_id: string | null;
  // Split with several people: each one's part (sums to shared_amount).
  shares?: TransactionShare[];
  // Typed in by the user: amount, day and deletion are editable.
  manual: boolean;
};

export type TransactionListResponse = {
  items: TransactionOut[];
  total: number;
  limit: number;
  offset: number;
};

export type TransactionFilters = {
  // Omitted month = all time (used by a debt's movement list).
  month?: string;
  category?: string | null;
  type?: TransactionType | null;
  debtId?: string | null;
  // Movements that name this person (as contact or in a split).
  contactId?: string | null;
  // Text search; without a month it looks through every month.
  q?: string | null;
  // Categories whose label matched the search (labels live in the app).
  qCategories?: string[];
  limit?: number;
};

export const transactionsQueryKey = (filters: TransactionFilters) =>
  ["transactions", filters] as const;

export function useTransactions(filters: TransactionFilters) {
  return useQuery({
    queryKey: transactionsQueryKey(filters),
    queryFn: async () => {
      const params: Record<string, string | number> = {
        limit: filters.limit ?? 200,
      };
      if (filters.month) params.month = filters.month;
      if (filters.debtId) params.debt_id = filters.debtId;
      if (filters.category) params.category = filters.category;
      if (filters.type) params.type = filters.type;
      if (filters.contactId) params.contact_id = filters.contactId;
      if (filters.q) params.q = filters.q;
      if (filters.q && filters.qCategories?.length) {
        params.q_categories = filters.qCategories.join(",");
      }
      const res = await api.get<TransactionListResponse>("/transactions", { params });
      return res.data;
    },
  });
}

export type SharedSummary = {
  covered_for_others: string; // others' parts of shared expenses, all time
  reimbursed: string; // what came back as "reimbursement" credits
  pending: string; // still owed to the user (only what has no person)
  // Per person: > 0 they owe the user, < 0 the user owes them.
  people: { contact_id: string; name: string; balance: string }[];
  items: TransactionOut[]; // latest shared debits, reimbursements and person movements
};

/** Every category the user has used (movements, budgets, rules). Under the
 * "transactions" key so a recategorized movement refreshes it. */
export function useUsedCategories() {
  return useQuery({
    queryKey: ["transactions", "categories"],
    queryFn: async () => (await api.get<string[]>("/transactions/categories")).data,
    staleTime: 5 * 60 * 1000,
  });
}

/** Built-in spending categories plus every custom one the user has. */
export function useSpendableCategories(): CategoryDef[] {
  const { data } = useUsedCategories();
  return useMemo(() => spendableCategories(data), [data]);
}

/** Running tab of shared expenses (GET /transactions/shared). Lives under
 * the "transactions" key, so every movement edit refreshes it. */
export function useSharedSummary() {
  return useQuery({
    queryKey: ["transactions", "shared"],
    queryFn: async () => (await api.get<SharedSummary>("/transactions/shared")).data,
  });
}

export type ContactLedger = {
  contact_id: string;
  name: string;
  balance: string; // > 0 they owe the user
  // Newest first; effect = what each movement adds to "they owe you".
  entries: { transaction: TransactionOut; effect: string }[];
};

/** Every movement behind one person's balance. */
export function useContactLedger(contactId: string | null) {
  return useQuery({
    queryKey: ["transactions", "shared", contactId],
    enabled: contactId !== null,
    queryFn: async () =>
      (await api.get<ContactLedger>(`/transactions/shared/${contactId}`)).data,
  });
}

export type TransactionPatch = {
  id: string;
  category?: string | null;
  merchant?: string | null;
  note?: string | null;
  // Cash expenses only — the backend rejects them on bank rows.
  amount?: number;
  occurred_at?: string;
  // Debits only; 0 = not shared.
  shared_amount?: number;
  // Debits only: the hand-entered debt this paid (lowers its balance); null unlinks.
  debt_id?: string | null;
  contact_id?: string | null;
  // Debits the user paid: one part per person; replaces shared_amount and
  // contact_id (the backend sets shared_amount to the sum). [] = not shared.
  shares?: { contact_id: string; amount: number }[];
};

/** A movement with no email (POST /transactions/manual). account "contact"
 * = an expense the person paid: shared_amount is their part. */
export type ManualMovement = {
  account: "davivienda" | "nequi" | "cash" | "contact";
  transaction_type: TransactionType;
  amount: number;
  merchant: string;
  category?: string | null;
  contact_id?: string | null;
  shared_amount?: number;
  note?: string | null;
  occurred_at?: string;
};

export function useCreateManualMovement() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (payload: ManualMovement) =>
      (await api.post<TransactionOut>("/transactions/manual", payload)).data,
    onSuccess: () => invalidateTransactionViews(qc),
  });
}

function invalidateTransactionViews(qc: ReturnType<typeof useQueryClient>) {
  // A debt link moves that debt's balance.
  qc.invalidateQueries({ queryKey: debtsQueryKey });
  // Category and amount feed every derived view, and cash rows also move the
  // Efectivo balance in Patrimonio.
  qc.invalidateQueries({ queryKey: ["transactions"] });
  // The fortnight position reads all of these.
  qc.invalidateQueries({ queryKey: ["cash-position"] });
  qc.invalidateQueries({ queryKey: budgetsQueryKey });
  qc.invalidateQueries({ queryKey: dashboardQueryKey });
  qc.invalidateQueries({ queryKey: ["insights"] });
  qc.invalidateQueries({ queryKey: accountsQueryKey });
}

export function useUpdateTransaction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...fields }: TransactionPatch) => {
      const res = await api.patch<TransactionOut>(`/transactions/${id}`, fields);
      return res.data;
    },
    onSuccess: () => invalidateTransactionViews(qc),
  });
}

/** Deletes a typed-in movement (the backend refuses rows from an email). */
export function useDeleteCashTransaction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      await api.delete(`/transactions/${id}`);
    },
    onSuccess: () => invalidateTransactionViews(qc),
  });
}
