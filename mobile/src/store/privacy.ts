import { create } from "zustand";

import { storage } from "../utils/storage";

const KEY = "trackit.sharedHidden";

type PrivacyState = {
  /** Amounts in the "Compartido" card are masked; survives reloads. */
  sharedHidden: boolean;
  toggleShared: () => void;
};

export const usePrivacy = create<PrivacyState>((set, get) => ({
  sharedHidden: false,
  toggleShared: () => {
    const sharedHidden = !get().sharedHidden;
    set({ sharedHidden });
    storage.setItem(KEY, sharedHidden ? "1" : "0").catch(() => {});
  },
}));

storage
  .getItem(KEY)
  .then((raw) => {
    if (raw) usePrivacy.setState({ sharedHidden: raw === "1" });
  })
  .catch(() => {});
