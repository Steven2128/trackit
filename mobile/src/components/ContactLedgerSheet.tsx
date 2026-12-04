import BottomSheet, { BottomSheetScrollView } from "./sheet";
import { useEffect, useMemo, useRef } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";

import {
  useContactLedger,
  type TransactionOut,
} from "../services/queries/transactions";
import { colors } from "../theme/colors";
import { formatShortDay } from "../utils/dates";
import MoneyText from "./MoneyText";
import { useWebSheet } from "./useWebSheet";

type Props = {
  contactId: string | null;
  masked?: boolean;
  onClose: () => void;
  /** Opens Movimientos filtered by this person. */
  onSeeAll: (contactId: string) => void;
};

/** Why the balance with one person is what it is: each movement with
 *  what it added or took away, all time (GET /transactions/shared/{id}). */
export default function ContactLedgerSheet({ contactId, masked = false, onClose, onSeeAll }: Props) {
  const sheetRef = useRef<BottomSheet>(null);
  const sheet = useWebSheet(contactId !== null);
  const snapPoints = useMemo(() => ["85%"], []);
  const { data, isLoading } = useContactLedger(contactId);

  useEffect(() => {
    if (contactId) sheetRef.current?.expand();
    else sheetRef.current?.close();
  }, [contactId]);

  if (!sheet.mounted) return null;

  const balance = Number(data?.balance ?? 0);
  const entries = data?.entries ?? [];
  const forYou = entries.reduce((s, e) => s + Math.max(Number(e.effect), 0), 0);
  const forThem = entries.reduce((s, e) => s + Math.max(-Number(e.effect), 0), 0);

  return (
    <BottomSheet
      ref={sheetRef}
      index={-1}
      snapPoints={snapPoints}
      enablePanDownToClose
      onClose={onClose}
      backgroundStyle={styles.bg}
      handleIndicatorStyle={styles.handle}
      {...sheet.props}
    >
      <BottomSheetScrollView contentContainerStyle={styles.body}>
        <Text style={styles.title}>Cuenta con {data?.name ?? "…"}</Text>
        {isLoading || !data ? (
          <ActivityIndicator color={colors.primary} style={{ marginTop: 24 }} />
        ) : (
          <>
            <View style={styles.summary}>
              <Text style={styles.summaryLabel}>
                {balance === 0 ? "Están al día" : balance > 0 ? "Te debe" : "Le debés"}
              </Text>
              {balance !== 0 ? (
                <MoneyText
                  value={Math.abs(balance)}
                  size="xl"
                  positive={balance > 0}
                  negative={balance < 0}
                  masked={masked}
                />
              ) : null}
              <Text style={styles.formula}>
                Suma a tu favor <MoneyText value={forYou} size="sm" masked={masked} />
                {"  ·  "}a favor de {data.name}{" "}
                <MoneyText value={forThem} size="sm" masked={masked} />
              </Text>
            </View>

            {entries.length === 0 ? (
              <Text style={styles.muted}>Todavía no hay movimientos con esta persona.</Text>
            ) : (
              entries.map(({ transaction: t, effect }) => {
                const e = Number(effect);
                return (
                  <View key={t.id} style={styles.entry}>
                    <View style={styles.entryBody}>
                      <Text style={styles.entryName} numberOfLines={1}>
                        {t.merchant ?? "Movimiento"}
                      </Text>
                      <Text style={styles.entryMeta} numberOfLines={2}>
                        {formatShortDay(t.occurred_at)} · {explain(t, e, data.name)}
                      </Text>
                    </View>
                    <MoneyText
                      value={Math.abs(e)}
                      size="md"
                      signed={e > 0}
                      negative={e < 0}
                      positive={e > 0}
                      masked={masked}
                    />
                  </View>
                );
              })
            )}

            {contactId ? (
              <Pressable
                style={({ pressed }) => [styles.seeAll, pressed && styles.pressed]}
                onPress={() => onSeeAll(contactId)}
              >
                <Text style={styles.seeAllText}>Ver en Movimientos</Text>
              </Pressable>
            ) : null}
            <Text style={styles.hint}>
              + suma a lo que te debe · − suma a lo que le debés. El saldo es la suma de todo.
            </Text>
          </>
        )}
      </BottomSheetScrollView>
    </BottomSheet>
  );
}

function explain(t: TransactionOut, effect: number, name: string): string {
  if (effect === 0) return "no cambia el saldo";
  if (t.category === "reimbursement") {
    return t.transaction_type === "credit"
      ? `${name} te pagó o te prestó`
      : `le pagaste o le prestaste a ${name}`;
  }
  if (t.source === "contact") return `gasto que pagó ${name}: tu parte`;
  if (t.shares && t.shares.length > 1) return `su parte de un gasto dividido`;
  return "su parte de un gasto que pagaste";
}

const styles = StyleSheet.create({
  bg: { backgroundColor: colors.surface },
  handle: { backgroundColor: colors.border },
  body: { padding: 16, paddingBottom: 48 },
  title: { color: colors.textPrimary, fontSize: 18, fontWeight: "700", marginBottom: 12 },
  summary: {
    backgroundColor: colors.surfaceMuted,
    borderRadius: 12,
    padding: 14,
    marginBottom: 12,
    gap: 4,
  },
  summaryLabel: { color: colors.textSecondary, fontSize: 12, textTransform: "uppercase", letterSpacing: 0.6 },
  formula: { color: colors.textSecondary, fontSize: 12, marginTop: 4 },
  entry: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingVertical: 10,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  entryBody: { flex: 1, gap: 2 },
  entryName: { color: colors.textPrimary, fontSize: 14, fontWeight: "600" },
  entryMeta: { color: colors.textSecondary, fontSize: 12 },
  muted: { color: colors.textSecondary, fontSize: 13 },
  seeAll: {
    marginTop: 16,
    alignSelf: "flex-start",
    borderWidth: 1,
    borderColor: colors.primary,
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 8,
  },
  seeAllText: { color: colors.primary, fontSize: 13, fontWeight: "600" },
  pressed: { opacity: 0.6 },
  hint: { color: colors.textSecondary, fontSize: 11, fontStyle: "italic", marginTop: 12 },
});
