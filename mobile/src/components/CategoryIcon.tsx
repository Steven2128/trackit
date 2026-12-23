import { Ionicons } from "@expo/vector-icons";
import { Image, StyleSheet, View } from "react-native";

import { getCategory } from "../utils/categories";

type Props = {
  categoryKey: string | null | undefined;
  size?: number;
  /** Movement direction; changes how some categories read (see getCategory). */
  type?: "debit" | "credit";
};

export default function CategoryIcon({ categoryKey, size = 36, type }: Props) {
  const cat = getCategory(categoryKey, type);
  return (
    <View
      accessibilityLabel={cat.label}
      style={[
        styles.wrap,
        {
          width: size,
          height: size,
          borderRadius: size / 2,
          // 15% alpha tint of the category color keeps icons legible on dark surfaces
          backgroundColor: `${cat.color}26`,
          // Characters (Cosmo, Wanda) get a ring so they stand out in lists.
          ...(cat.image ? { borderWidth: 2, borderColor: cat.color } : null),
        },
      ]}
    >
      {cat.image ? (
        <Image
          source={cat.image}
          style={{ width: size * 0.76, height: size * 0.76 }}
          resizeMode="contain"
        />
      ) : (
        <Ionicons name={cat.icon} size={size * 0.5} color={cat.color} />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    alignItems: "center",
    justifyContent: "center",
  },
});
