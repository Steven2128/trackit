import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../api";

export type DiaryDay = {
  day: string;
  total: string;
  groups: Record<string, string>;
  fixed: Record<string, string>;
  note: string | null;
};

export type Diary = {
  start: string;
  end: string;
  cap_per_day: string | null;
  balance: string | null;
  sobre: string;
  gustos: { limit: string; spent: string; left: string } | null;
  days: DiaryDay[];
};

const diaryQueryKey = ["diary"] as const;

export function useDiary() {
  return useQuery({
    queryKey: diaryQueryKey,
    queryFn: async () => (await api.get<Diary>("/cashflow/diary")).data,
  });
}

export function useSetDayNote() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ day, note }: { day: string; note: string }) => {
      await api.put(`/cashflow/diary/${day}/note`, { note });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: diaryQueryKey }),
  });
}
