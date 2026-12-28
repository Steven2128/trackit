import { useIsFetching } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors } from "../theme/colors";

const DELAY_MS = 5000;

/**
 * The API sleeps when idle (Render free plan) and takes about a minute to
 * wake up. Explains the spinner when a first load is taking too long.
 */
export default function ServerWakeNotice() {
  const loading = useIsFetching({ predicate: (q) => q.state.data === undefined }) > 0;
  const [slow, setSlow] = useState(false);

  useEffect(() => {
    if (!loading) {
      setSlow(false);
      return;
    }
    const timer = setTimeout(() => setSlow(true), DELAY_MS);
    return () => clearTimeout(timer);
  }, [loading]);

  if (!slow) return null;

  return (
    <View style={styles.wrap} pointerEvents="none" accessibilityLiveRegion="polite">
      <Text style={styles.text}>Despertando el servidor… puede tardar hasta un minuto.</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { position: "absolute", left: 16, right: 16, bottom: 96, alignItems: "center" },
  text: {
    color: "#fff",
    backgroundColor: colors.primary,
    paddingVertical: 10,
    paddingHorizontal: 16,
    borderRadius: 10,
    overflow: "hidden",
    textAlign: "center",
  },
});
