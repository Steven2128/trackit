import { Ionicons } from "@expo/vector-icons";
import { useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";

import {
  parseRef,
  plainName,
  useCashPosition,
  type CashPosition,
  type PositionLine,
  type PositionStatus,
  type PositionWindow,
} from "../services/queries/cashPosition";
import { colors } from "../theme/colors";
import { formatCOP } from "../utils/currency";
import { formatIsoDay } from "../utils/dates";
import MoneyText from "./MoneyText";
import ObligationAmountSheet from "./ObligationAmountSheet";
import PayObligationSheet from "./PayObligationSheet";

const STATUS: Record<PositionStatus, { label: string; color: string; soft: string }> = {
  confirmed: { label: "Confirmado", color: colors.success, soft: colors.successSoft },
  provisional: { label: "Con estimados", color: colors.warning, soft: colors.warningSoft },
  indeterminate: { label: "Faltan datos", color: colors.danger, soft: colors.dangerSoft },
};

/** "Tu quincena": what is really free until the payday after next, and
 *  what's left to pay, window by window — the plan the user does by hand
 *  on payday (GET /cashflow/position). */
export default function FortnightCard() {
  const { data, isLoading, isError, refetch } = useCashPosition();
  const [paying, setPaying] = useState<PositionLine | null>(null);
  const [typing, setTyping] = useState<PositionLine | null>(null);

  if (isLoading) {
    return (
      <View style={[styles.card, styles.centered]}>
        <ActivityIndicator color={colors.primary} />
      </View>
    );
  }
  if (isError || !data) {
    return (
      <Pressable style={[styles.card, styles.centered]} onPress={() => refetch()}>
        <Text style={styles.muted}>No pudimos calcular tu quincena. Toca para reintentar.</Text>
      </Pressable>
    );
  }

  return (
    <View style={styles.card}>
      <Header data={data} />
      <Allowance data={data} />
      <Progress data={data} />
      <AskAmounts data={data} onType={setTyping} />
      {data.windows.map((w, i) =>
        w.obligations.length === 0 ? null : (
          <WindowBlock
            key={w.start}
            window={w}
            first={i === 0}
            onPay={setPaying}
            onType={setTyping}
          />
        ),
      )}
      <QuietWindows windows={data.windows.slice(1).filter((w) => w.obligations.length === 0)} />
      <LaterBlock lines={data.later ?? []} onPay={setPaying} onType={setTyping} />
      <Warnings data={data} />
      <PayObligationSheet line={paying} onClose={() => setPaying(null)} />
      <ObligationAmountSheet line={typing} onClose={() => setTyping(null)} />
    </View>
  );
}

function Header({ data }: { data: CashPosition }) {
  const status = STATUS[data.status];
  const free = Number(data.free);
  const until = data.windows.length > 1 ? data.windows[data.windows.length - 1].start : data.horizon_end;
  return (
    <>
      <View style={styles.headerRow}>
        <Text style={styles.kicker}>Tu quincena · hasta el {formatIsoDay(until)}</Text>
        <View style={[styles.badge, { backgroundColor: status.soft }]}>
          <Text style={[styles.badgeText, { color: status.color }]}>{status.label}</Text>
        </View>
      </View>
      <Text style={styles.freeLabel}>
        {data.status === "indeterminate" ? "Libre como mucho" : "Libre de verdad"}
      </Text>
      <MoneyText
        value={data.free}
        size="xl"
        style={free < 0 ? { color: colors.danger } : undefined}
      />
      <Text style={styles.breakdown}>
        Tienes <MoneyText value={data.balance} size="sm" style={styles.breakdownMoney} />
        {Number(data.held_for_others) > 0 ? (
          <>
            {" "}· no es tuyo{" "}
            <MoneyText value={data.held_for_others} size="sm" style={styles.breakdownMoney} />
          </>
        ) : null}
        {Number(data.reserve_for_later) > 0 ? (
          <>
            {" "}· apartado para después{" "}
            <MoneyText value={data.reserve_for_later} size="sm" style={styles.breakdownMoney} />
          </>
        ) : null}
      </Text>
      {data.deficit ? (
        <Text style={styles.deficit}>
          Te faltan <MoneyText value={data.deficit.amount} size="sm" style={{ color: colors.danger }} />{" "}
          desde el {formatIsoDay(data.deficit.window_start)}
          {data.deficit.obligations.length ? ` para ${data.deficit.obligations.join(", ")}` : ""}.
        </Text>
      ) : null}
    </>
  );
}

/** What today can take without eating into the next days, and a warning once
 *  the treats of the day are over it. */
function Allowance({ data }: { data: CashPosition }) {
  const a = data.allowance;
  if (!a) return null;
  const perDay = Number(a.per_day);
  const left = Number(a.left_today);
  const spent = Number(a.spent_today);
  const payday = formatIsoDay(a.next_payday);
  const noRoom = perDay === 0 && !a.over;
  const tone = a.over ? colors.danger : noRoom ? colors.warning : colors.success;
  const soft = a.over ? colors.dangerSoft : noRoom ? colors.warningSoft : colors.successSoft;
  return (
    <View style={[styles.allow, { backgroundColor: soft }]}>
      <Text style={[styles.allowTitle, { color: tone }]}>
        {a.over
          ? "Hoy ya te pasaste por"
          : noRoom
            ? "Hoy no hay margen para gastos extra"
            : "Hoy puedes gastar sin pasarte"}
      </Text>
      {noRoom ? null : <MoneyText value={a.over ? -left : left} size="lg" style={{ color: tone }} />}
      <Text style={styles.allowMeta}>
        {noRoom
          ? `Todo lo libre está apartado hasta el ${payday}.`
          : a.over
            ? `Tu parte del día era ~${formatCOP(perDay)} y gastaste ${formatCOP(spent)}. Lo que te pasas sale de los próximos días.`
            : `~${formatCOP(perDay)} por día hasta el ${payday} (${a.days_left} ${a.days_left === 1 ? "día" : "días"})${
                spent > 0 ? ` · ya gastaste ${formatCOP(spent)} hoy` : ""
              }.`}
      </Text>
    </View>
  );
}

/** What's left to pay, one subtotal per payday (each block is paid with its
 *  own income, so a single total reads as if it were all due now). Savings
 *  are listed apart: they're not a debt. */
function Progress({ data }: { data: CashPosition }) {
  const groups = [
    ...data.windows.map((w, i) => ({ key: w.start, label: windowTitle(w, i === 0), lines: w.obligations })),
    // What's due later this month counts too: it stays until it's paid.
    { key: "later", label: "Más adelante este mes", lines: data.later ?? [] },
  ];
  const rows = groups
    .map((g) => ({ ...g, ...sumLines(g.lines.filter((l) => !isSaving(l))) }))
    .filter((g) => g.total > 0);
  const savings = sumLines(groups.flatMap((g) => g.lines).filter(isSaving));
  if (rows.length === 0 && savings.total === 0) return null;
  return (
    <View style={styles.progress}>
      {rows.length > 0 ? <Text style={styles.progressLabel}>Te queda por pagar</Text> : null}
      {rows.map((g) => (
        <ProgressRow key={g.key} label={g.label} left={g.left} total={g.total} />
      ))}
      {savings.total > 0 ? (
        <>
          <Text style={styles.progressLabel}>Ahorro por apartar</Text>
          <ProgressRow label="No es una deuda" left={savings.left} total={savings.total} />
        </>
      ) : null}
    </View>
  );
}

function ProgressRow({ label, left, total }: { label: string; left: number; total: number }) {
  const pct = Math.min(100, ((total - left) / total) * 100);
  return (
    <View style={styles.progressGroup}>
      <View style={styles.progressRow}>
        <Text style={[styles.muted, styles.progressName]}>{label}</Text>
        <Text style={styles.progressValue}>
          <MoneyText value={left} size="sm" /> <Text style={styles.muted}>de </Text>
          <MoneyText value={total} size="sm" style={styles.muted} />
        </Text>
      </View>
      <View style={styles.track}>
        <View style={[styles.fill, { width: `${pct}%` }]} />
      </View>
    </View>
  );
}

// ponytail: savings are recognised by name ("Ahorro …"); add a flag on
// planned_payments if a saving ever gets another name.
const isSaving = (l: PositionLine) => /^ahorro\b/i.test(plainName(l.name));

function sumLines(lines: PositionLine[]) {
  // Money kept for a payment leaves with it, so it's part of what's left.
  const held = lines.reduce((s, l) => s + Number(l.held ?? 0), 0);
  return {
    total: lines.reduce((s, l) => s + Number(l.total), 0) + held,
    left: lines.reduce((s, l) => s + Number(l.amount), 0) + held,
  };
}

function windowTitle(w: PositionWindow, first: boolean) {
  return first
    ? "Antes de tu próxima nómina"
    : `Con ${w.income_names.map(plainName).join(" + ") || "lo que entra"} · ${formatIsoDay(w.start)}`;
}

/** Bills that vary are asked for, not guessed: one chip per bill whose
 *  amount for this month isn't typed yet. */
function AskAmounts({
  data,
  onType,
}: {
  data: CashPosition;
  onType: (line: PositionLine) => void;
}) {
  const lines = [...data.windows.flatMap((w) => w.obligations), ...(data.later ?? [])].filter(
    (l) => l.needs_amount && parseRef(l.ref) !== null,
  );
  if (lines.length === 0) return null;
  return (
    <View style={styles.ask}>
      <View style={styles.askHeader}>
        <Ionicons name="create-outline" size={16} color={colors.warning} />
        <Text style={styles.askTitle}>
          Escribe cuánto {lines.length === 1 ? "llegó este pago" : `llegaron estos ${lines.length} pagos`}
        </Text>
      </View>
      <Text style={styles.askHint}>
        Mientras no los escribas, aparto lo último que pagaste.
      </Text>
      <View style={styles.askChips}>
        {lines.map((l) => (
          <Pressable
            key={l.ref}
            onPress={() => onType(l)}
            style={({ pressed }) => [styles.askChip, pressed && { opacity: 0.6 }]}
          >
            <Text style={styles.askChipText}>
              {plainName(l.name)}
              {l.due ? ` · ${formatIsoDay(l.due)}` : ""}
            </Text>
          </Pressable>
        ))}
      </View>
    </View>
  );
}

function WindowBlock({
  window: w,
  first,
  onPay,
  onType,
}: {
  window: PositionWindow;
  first: boolean;
  onPay: (line: PositionLine) => void;
  onType: (line: PositionLine) => void;
}) {
  const title = windowTitle(w, first);
  return (
    <View style={styles.window}>
      <View style={styles.windowHeader}>
        <Text style={styles.windowTitle}>{title}</Text>
        {Number(w.income) > 0 ? (
          <MoneyText value={w.income} size="sm" positive signed />
        ) : null}
      </View>
      {w.obligations.length === 0 ? (
        <Text style={styles.muted}>Nada que pagar acá.</Text>
      ) : (
        w.obligations.map((line, i) => (
          <LineRow key={(line.ref ?? line.name) + i} line={line} onPay={onPay} onType={onType} />
        ))
      )}
      <View style={styles.windowFooter}>
        <Text style={styles.muted}>Te queda</Text>
        <MoneyText
          value={w.balance_after}
          size="sm"
          style={Number(w.balance_after) < 0 ? { color: colors.danger } : undefined}
        />
      </View>
    </View>
  );
}

function LineRow({
  line,
  onPay,
  onType,
}: {
  line: PositionLine;
  onPay: (l: PositionLine) => void;
  onType: (l: PositionLine) => void;
}) {
  const done = Number(line.amount) === 0;
  const paid = Number(line.total) - Number(line.amount);
  const held = Number(line.held ?? 0);
  // Paid lines open the sheet too, to undo a payment marked by mistake.
  const payable = parseRef(line.ref) !== null;
  return (
    <View style={styles.line}>
      <Ionicons
        name={done ? "checkmark-circle" : "ellipse-outline"}
        size={18}
        color={done ? colors.success : colors.textSecondary}
      />
      <View style={styles.lineBody}>
        <Text style={[styles.lineName, done && styles.lineDone]} numberOfLines={1}>
          {plainName(line.name)}
          {line.needs_amount ? (
            <Text style={styles.estimated}> · falta el monto</Text>
          ) : line.estimated ? (
            <Text style={styles.estimated}> · estimado</Text>
          ) : null}
        </Text>
        <Text style={styles.lineMeta}>
          {line.due ? `vence ${formatIsoDay(line.due)}` : "sin fecha"}
          {!done && paid > 0 ? (
            <>
              {" "}· pagaste <MoneyText value={paid} size="sm" style={styles.lineMetaMoney} />
            </>
          ) : null}
          {held > 0 ? (
            <>
              {" "}· incluye{" "}
              <MoneyText value={held} size="sm" style={styles.lineMetaMoney} /> que no es tuyo
            </>
          ) : null}
          {line.shared_pct ? (
            <>
              {" "}· te devuelven{" "}
              <MoneyText
                value={Math.round((Number(line.total) * line.shared_pct) / 100)}
                size="sm"
                style={styles.lineMetaMoney}
              />
            </>
          ) : null}
        </Text>
      </View>
      {/* Tapping the amount types this month's figure (or fixes it). */}
      <Pressable
        onPress={() => onType(line)}
        disabled={!payable || done}
        accessibilityLabel={`Escribir el monto de ${plainName(line.name)}`}
      >
        <MoneyText
          value={Number(done ? line.total : line.amount) + held}
          size="sm"
          style={done ? styles.lineDone : line.needs_amount ? styles.estimated : undefined}
        />
      </Pressable>
      {payable && line.needs_amount && !done ? (
        <Pressable
          onPress={() => onType(line)}
          style={({ pressed }) => [styles.payBtn, styles.amountBtn, pressed && { opacity: 0.6 }]}
          accessibilityLabel={`Escribir el monto de ${plainName(line.name)}`}
        >
          <Text style={[styles.payText, styles.amountText]}>Monto</Text>
        </Pressable>
      ) : payable ? (
        <Pressable
          onPress={() => onPay(line)}
          style={({ pressed }) => [styles.payBtn, pressed && { opacity: 0.6 }]}
          accessibilityLabel={`${done ? "Ver pago de" : "Pagar"} ${plainName(line.name)}`}
        >
          <Text style={styles.payText}>{done ? "Ver" : "Pagar"}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

/** Due later this month, past the horizon (the rent on the 24th): shown so
 *  nothing pending disappears until it's paid; not part of "libre". */
function LaterBlock({
  lines,
  onPay,
  onType,
}: {
  lines: PositionLine[];
  onPay: (l: PositionLine) => void;
  onType: (l: PositionLine) => void;
}) {
  if (lines.length === 0) return null;
  return (
    <View style={styles.window}>
      <View style={styles.windowHeader}>
        <Text style={styles.windowTitle}>Más adelante este mes</Text>
      </View>
      {lines.map((line, i) => (
        <LineRow key={(line.ref ?? line.name) + i} line={line} onPay={onPay} onType={onType} />
      ))}
      <Text style={styles.muted}>Se paga con la nómina anterior; no se descuenta de lo libre todavía.</Text>
    </View>
  );
}

/** Paydays with nothing due, folded into one line so the card stays short. */
function QuietWindows({ windows }: { windows: PositionWindow[] }) {
  if (windows.length === 0) return null;
  const last = windows[windows.length - 1];
  const names = windows.map(
    (w) => `${w.income_names.map(plainName).join(" + ") || "lo que entra"} (${formatIsoDay(w.start)})`,
  );
  return (
    <View style={styles.quiet}>
      <Ionicons name="checkmark-done-outline" size={14} color={colors.success} />
      <Text style={styles.quietText}>
        Sin pagos con {names.join(" ni con ")}. Con eso, el {formatIsoDay(last.start)} te
        quedarían <MoneyText value={last.balance_after} size="sm" style={styles.quietMoney} />.
      </Text>
    </View>
  );
}

function Warnings({ data }: { data: CashPosition }) {
  const items = [
    ...data.missing.map((m) => `Falta: ${m}`),
    ...data.overdue.map((o) => `Vencido: ${o}`),
    ...data.late_incomes.map((i) => `No llegó todavía: ${i}`),
    ...data.notes,
  ];
  if (items.length === 0) return null;
  return (
    <View style={styles.warnings}>
      {items.map((t) => (
        <View key={t} style={styles.warningRow}>
          <Ionicons name="alert-circle-outline" size={14} color={colors.warning} />
          <Text style={styles.warningText}>{t}</Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.surface,
    borderRadius: 16,
    padding: 16,
    marginBottom: 16,
    gap: 4,
  },
  centered: { alignItems: "center", justifyContent: "center", minHeight: 120 },
  muted: { color: colors.textSecondary, fontSize: 12 },
  headerRow: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  kicker: {
    color: colors.textSecondary,
    fontSize: 11,
    textTransform: "uppercase",
    letterSpacing: 0.6,
  },
  badge: { borderRadius: 999, paddingHorizontal: 8, paddingVertical: 3 },
  badgeText: { fontSize: 11, fontWeight: "700" },
  freeLabel: { color: colors.textSecondary, fontSize: 13, marginTop: 8 },
  breakdown: { color: colors.textSecondary, fontSize: 12, marginTop: 2 },
  breakdownMoney: { color: colors.textSecondary, fontWeight: "600" },
  deficit: { color: colors.danger, fontSize: 12, marginTop: 6 },
  allow: { marginTop: 12, borderRadius: 12, padding: 12, gap: 2 },
  allowTitle: { fontSize: 13, fontWeight: "700" },
  allowMeta: { color: colors.textSecondary, fontSize: 12 },
  progress: { marginTop: 12, gap: 6 },
  progressGroup: { gap: 4 },
  progressRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "baseline", gap: 8 },
  progressName: { flex: 1 },
  progressLabel: { color: colors.textPrimary, fontSize: 13, fontWeight: "600" },
  progressValue: { color: colors.textPrimary },
  track: { height: 6, borderRadius: 3, backgroundColor: colors.background, overflow: "hidden" },
  fill: { height: 6, borderRadius: 3, backgroundColor: colors.success },
  window: {
    marginTop: 12,
    backgroundColor: colors.background,
    borderRadius: 12,
    padding: 12,
    gap: 8,
  },
  windowHeader: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  windowTitle: { color: colors.textPrimary, fontSize: 13, fontWeight: "600", flex: 1 },
  windowFooter: {
    flexDirection: "row",
    justifyContent: "space-between",
    borderTopWidth: 1,
    borderTopColor: colors.border,
    paddingTop: 8,
  },
  line: { flexDirection: "row", alignItems: "center", gap: 10 },
  lineBody: { flex: 1, minWidth: 0 },
  lineName: { color: colors.textPrimary, fontSize: 14 },
  lineDone: { color: colors.textSecondary, textDecorationLine: "line-through" },
  lineMeta: { color: colors.textSecondary, fontSize: 11 },
  lineMetaMoney: { color: colors.textSecondary },
  estimated: { color: colors.warning, fontSize: 11 },
  payBtn: {
    borderWidth: 1,
    borderColor: colors.primary,
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 5,
  },
  payText: { color: colors.primary, fontSize: 12, fontWeight: "700" },
  amountBtn: { borderColor: colors.warning },
  amountText: { color: colors.warning },
  ask: {
    marginTop: 12,
    backgroundColor: colors.warningSoft,
    borderRadius: 12,
    padding: 12,
    gap: 6,
  },
  askHeader: { flexDirection: "row", alignItems: "center", gap: 6 },
  askTitle: { color: colors.textPrimary, fontSize: 13, fontWeight: "600", flex: 1 },
  askHint: { color: colors.textSecondary, fontSize: 12 },
  askChips: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  askChip: {
    borderWidth: 1,
    borderColor: colors.warning,
    borderRadius: 999,
    paddingHorizontal: 12,
    paddingVertical: 6,
    backgroundColor: colors.surface,
  },
  askChipText: { color: colors.textPrimary, fontSize: 12, fontWeight: "600" },
  quiet: { flexDirection: "row", gap: 6, alignItems: "flex-start", marginTop: 12 },
  quietText: { color: colors.textSecondary, fontSize: 12, flex: 1, lineHeight: 17 },
  quietMoney: { color: colors.textPrimary, fontWeight: "600" },
  warnings: { marginTop: 10, gap: 4 },
  warningRow: { flexDirection: "row", gap: 6, alignItems: "flex-start" },
  warningText: { color: colors.textSecondary, fontSize: 12, flex: 1 },
});
