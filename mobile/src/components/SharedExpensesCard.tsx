import { Ionicons } from "@expo/vector-icons";
import type { BottomTabNavigationProp } from "@react-navigation/bottom-tabs";
import { useNavigation } from "@react-navigation/native";
import { useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import type { AppTabParamList } from "../navigation/AppStack";

import { useSharedSummary, type TransactionOut } from "../services/queries/transactions";
import { usePrivacy } from "../store/privacy";
import { colors } from "../theme/colors";
import { daysAgo, formatShortDay } from "../utils/dates";
import CategoryPickerSheet from "./CategoryPickerSheet";
import ContactLedgerSheet from "./ContactLedgerSheet";
import MoneyText from "./MoneyText";
import PersonMovementSheet, { type PersonMovementPreset } from "./PersonMovementSheet";
import TransactionRow from "./TransactionRow";

const COLLAPSED = 3;

/** Who owes whom with each person the user shares expenses or lends money
 * with, plus the movements behind it. Hidden until there's someone or
 * something shared. */
export default function SharedExpensesCard() {
  const { data } = useSharedSummary();
  const [expanded, setExpanded] = useState(false);
  const [editing, setEditing] = useState<TransactionOut | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [preset, setPreset] = useState<PersonMovementPreset | null>(null);
  const [ledgerOf, setLedgerOf] = useState<string | null>(null);
  // People with nothing pending fold under "Al día" until asked for.
  const [showEven, setShowEven] = useState(false);
  const hidden = usePrivacy((s) => s.sharedHidden);
  const toggleHidden = usePrivacy((s) => s.toggleShared);
  const navigation = useNavigation<BottomTabNavigationProp<AppTabParamList>>();

  const people = data?.people ?? [];
  const legacyPending = Number(data?.pending ?? 0);
  const hasLegacy = Number(data?.covered_for_others ?? 0) > 0 || Number(data?.reimbursed ?? 0) > 0;
  if (!data || (people.length === 0 && !hasLegacy)) return null;

  const person = people.find((p) => p.contact_id === selected) ?? null;
  const filtered = person
    ? data.items.filter(
        (t) =>
          t.contact_id === person.contact_id ||
          t.shares?.some((sh) => sh.contact_id === person.contact_id),
      )
    : data.items;
  const items = expanded ? filtered : filtered.slice(0, COLLAPSED);

  const owing = people.filter((p) => Number(p.balance) !== 0);
  const even = people.filter((p) => Number(p.balance) === 0);
  const evenCount = even.length + (hasLegacy && legacyPending <= 0 ? 1 : 0);
  // A selected person stays visible even when settled.
  const evenOpen = showEven || even.some((p) => p.contact_id === selected);

  function renderPerson(p: (typeof people)[number]) {
    const balance = Number(p.balance);
    const isSel = selected === p.contact_id;
    return (
      <View key={p.contact_id}>
        <Pressable
          style={({ pressed }) => [styles.person, isSel && styles.personSel, pressed && styles.pressed]}
          onPress={() => setSelected(isSel ? null : p.contact_id)}
        >
          <Text style={styles.personName}>{p.name}</Text>
          {balance === 0 ? (
            <Text style={styles.even}>Están al día</Text>
          ) : (
            <Text style={styles.balanceText}>
              {balance > 0 ? "te debe " : "le debés "}
              <MoneyText
                value={Math.abs(balance)}
                size="md"
                positive={balance > 0}
                negative={balance < 0}
                masked={hidden}
              />
            </Text>
          )}
        </Pressable>
        {isSel ? (
          <View style={styles.actions}>
            <Pressable
              style={[styles.actionBtn, styles.actionGhost]}
              onPress={() => setLedgerOf(p.contact_id)}
            >
              <Text style={[styles.actionText, styles.actionGhostText]}>¿Por qué este saldo?</Text>
            </Pressable>
            {balance !== 0 ? (
              <Pressable style={styles.actionBtn} onPress={() => settle(balance, p.contact_id)}>
                <Text style={styles.actionText}>
                  {balance > 0 ? "Me pagó todo" : "Le pagué todo"}
                </Text>
              </Pressable>
            ) : null}
            <Pressable
              style={[styles.actionBtn, styles.actionGhost]}
              onPress={() => setPreset({ kind: "theyPaid", contactId: p.contact_id })}
            >
              <Text style={[styles.actionText, styles.actionGhostText]}>Pagó un gasto</Text>
            </Pressable>
            <Pressable
              style={[styles.actionBtn, styles.actionGhost]}
              onPress={() => setPreset({ kind: "received", contactId: p.contact_id })}
            >
              <Text style={[styles.actionText, styles.actionGhostText]}>Otro movimiento</Text>
            </Pressable>
          </View>
        ) : null}
      </View>
    );
  }

  function settle(balance: number, contactId: string) {
    setPreset(
      balance > 0
        ? { kind: "received", contactId, amount: balance }
        : { kind: "sent", contactId, amount: -balance },
    );
  }

  return (
    <View>
      <View style={styles.header}>
        <View style={styles.headerLeft}>
          <Text style={styles.label}>Compartido</Text>
          <Pressable
            onPress={toggleHidden}
            hitSlop={8}
            accessibilityLabel={hidden ? "Mostrar montos" : "Ocultar montos"}
            style={({ pressed }) => pressed && styles.pressed}
          >
            <Ionicons
              name={hidden ? "eye-off-outline" : "eye-outline"}
              size={15}
              color={colors.textSecondary}
            />
          </Pressable>
        </View>
        <Pressable
          onPress={() => setPreset({ kind: "received", contactId: selected })}
          hitSlop={8}
        >
          <Text style={styles.link}>+ Registrar</Text>
        </Pressable>
      </View>

      <View style={styles.summary}>
        {owing.map(renderPerson)}
        {evenCount > 0 ? (
          <Pressable
            onPress={() => {
              if (!evenOpen) return setShowEven(true);
              setShowEven(false);
              if (even.some((p) => p.contact_id === selected)) setSelected(null);
            }}
            hitSlop={6}
            style={({ pressed }) => [styles.evenToggle, pressed && styles.pressed]}
            accessibilityLabel={evenOpen ? "Ocultar los que están al día" : "Ver los que están al día"}
          >
            <Text style={styles.evenToggleText}>
              {owing.length === 0 ? "Todos al día" : "Al día"} ({evenCount})
            </Text>
            <Ionicons
              name={evenOpen ? "chevron-up" : "chevron-down"}
              size={14}
              color={colors.textSecondary}
            />
          </Pressable>
        ) : null}
        {evenOpen ? even.map(renderPerson) : null}
        {hasLegacy && (legacyPending > 0 || evenOpen) ? (
          <View style={styles.person}>
            <Text style={styles.personName}>Sin persona asignada</Text>
            {legacyPending > 0 ? (
              <Text style={styles.balanceText}>
                te deben <MoneyText value={legacyPending} size="md" positive masked={hidden} />
              </Text>
            ) : (
              <Text style={styles.even}>Están al día</Text>
            )}
          </View>
        ) : null}
        <Text style={styles.hint}>
          {people.length === 0
            ? "Tocá + Registrar para agregar a alguien (Jesús, un amigo) y llevar la cuenta con cada uno."
            : "Tocá a una persona para ver sus movimientos, por qué te debe lo que te debe y saldar. Para asignar un movimiento, abrilo y elegí la persona."}
        </Text>
      </View>

      {items.map((t) => (
        <Pressable key={t.id} onPress={() => setEditing(t)}>
          <TransactionRow
            merchant={t.merchant}
            category={t.category}
            amount={t.amount}
            type={t.transaction_type}
            whenLabel={whenLabel(t.occurred_at)}
            note={t.note}
            sharedAmount={t.shared_amount}
            masked={hidden}
          />
        </Pressable>
      ))}
      {filtered.length > COLLAPSED ? (
        <Pressable onPress={() => setExpanded((e) => !e)} hitSlop={8} style={styles.more}>
          <Text style={styles.link}>{expanded ? "Ver menos" : `Ver todo (${filtered.length})`}</Text>
        </Pressable>
      ) : null}

      <CategoryPickerSheet
        isVisible={editing !== null}
        transaction={editing}
        onClose={() => setEditing(null)}
      />
      <PersonMovementSheet preset={preset} onClose={() => setPreset(null)} />
      <ContactLedgerSheet
        contactId={ledgerOf}
        masked={hidden}
        onClose={() => setLedgerOf(null)}
        onSeeAll={(contact) => {
          setLedgerOf(null);
          navigation.navigate("Transactions", { contact });
        }}
      />
    </View>
  );
}

function whenLabel(iso: string): string {
  const ago = daysAgo(iso);
  if (ago === 0) return "hoy";
  if (ago === 1) return "ayer";
  return formatShortDay(iso);
}

const styles = StyleSheet.create({
  header: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "baseline",
    marginTop: 20,
    marginBottom: 8,
  },
  headerLeft: { flexDirection: "row", alignItems: "center", gap: 8 },
  label: {
    color: colors.textSecondary,
    fontSize: 11,
    textTransform: "uppercase",
    letterSpacing: 0.6,
  },
  link: { color: colors.primary, fontSize: 12, fontWeight: "600" },
  more: { paddingVertical: 8, alignItems: "center" },
  summary: {
    backgroundColor: colors.surface,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 10,
    marginBottom: 8,
    gap: 2,
  },
  person: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingVertical: 8,
    paddingHorizontal: 6,
    borderRadius: 8,
    gap: 8,
  },
  personSel: { backgroundColor: colors.primarySoft },
  pressed: { opacity: 0.6 },
  personName: { color: colors.textPrimary, fontSize: 14, fontWeight: "600", flexShrink: 1 },
  balanceText: { color: colors.textSecondary, fontSize: 13 },
  even: { color: colors.textSecondary, fontSize: 13 },
  evenToggle: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    paddingVertical: 8,
    paddingHorizontal: 6,
  },
  evenToggleText: { color: colors.textSecondary, fontSize: 13, fontWeight: "600" },
  actions: { flexDirection: "row", flexWrap: "wrap", gap: 8, paddingHorizontal: 6, paddingBottom: 8 },
  actionBtn: {
    backgroundColor: colors.primary,
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 7,
  },
  actionGhost: { backgroundColor: "transparent", borderWidth: 1, borderColor: colors.border },
  actionText: { color: "#fff", fontSize: 12, fontWeight: "600" },
  actionGhostText: { color: colors.textPrimary },
  hint: { color: colors.textSecondary, fontSize: 11, fontStyle: "italic", marginTop: 6, paddingHorizontal: 6 },
});
