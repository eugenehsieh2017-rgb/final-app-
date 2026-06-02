import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { theme } from '../theme';

export default function ScoreCard({ title, score, details }) {
  let scoreColor = theme.colors.primary;
  if (score < 60) scoreColor = theme.colors.danger;
  else if (score < 80) scoreColor = '#d29922'; // Yellow warning

  return (
    <View style={styles.card}>
      <Text style={styles.title}>{title}</Text>
      <View style={styles.content}>
        <View style={[styles.circle, { borderColor: scoreColor }]}>
          <Text style={[styles.scoreText, { color: scoreColor }]}>{score}</Text>
        </View>
        <View style={styles.details}>
          {details && details.map((item, idx) => (
            <View key={idx} style={styles.detailRow}>
              <Text style={styles.bullet}>•</Text>
              <Text style={styles.detailText}>{item}</Text>
            </View>
          ))}
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: 'rgba(22, 27, 34, 0.8)',
    borderWidth: 1,
    borderColor: theme.colors.border,
    borderRadius: 12,
    padding: 16,
    width: '95%',
    maxWidth: '100%',
  },
  title: {
    color: theme.colors.text,
    fontSize: 16,
    fontWeight: 'bold',
    marginBottom: 12,
  },
  content: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  circle: {
    width: 60,
    height: 60,
    borderRadius: 30,
    borderWidth: 4,
    justifyContent: 'center',
    alignItems: 'center',
    marginRight: 16,
  },
  scoreText: {
    fontSize: 22,
    fontWeight: '900',
  },
  details: {
    flex: 1,
  },
  detailRow: {
    flexDirection: 'row',
    marginBottom: 4,
  },
  bullet: {
    color: theme.colors.primary,
    marginRight: 6,
    fontSize: 14,
  },
  detailText: {
    color: theme.colors.textMuted,
    fontSize: 13,
  }
});
