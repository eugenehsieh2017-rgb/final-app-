import React from 'react';
import { View, Text, StyleSheet, ActivityIndicator } from 'react-native';
import { theme } from '../theme';

export default function TimelineProgress({ steps }) {
  return (
    <View style={styles.container}>
      {steps.map((step, index) => {
        const isLast = index === steps.length - 1;
        const isDone = step.status === 'done';
        const isLoading = step.status === 'loading';
        
        return (
          <View key={index} style={styles.stepContainer}>
            <View style={styles.iconColumn}>
              {isDone ? (
                <View style={styles.circleDone}>
                  <Text style={styles.checkMark}>✓</Text>
                </View>
              ) : isLoading ? (
                <ActivityIndicator size="small" color={theme.colors.primary} />
              ) : (
                <View style={styles.circlePending} />
              )}
              {!isLast && <View style={[styles.line, isDone && styles.lineDone]} />}
            </View>
            <View style={styles.textColumn}>
              <Text style={[styles.stepText, (isDone || isLoading) ? styles.textActive : styles.textPending]}>
                {step.text}
              </Text>
              {step.detail && (
                <Text style={styles.detailText}>{step.detail}</Text>
              )}
            </View>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    paddingVertical: 10,
    width: '95%',
    backgroundColor: 'rgba(22, 27, 34, 0.8)',
    borderRadius: 12,
    borderWidth: 1,
    borderColor: theme.colors.border,
    padding: 15,
  },
  stepContainer: {
    flexDirection: 'row',
  },
  iconColumn: {
    alignItems: 'center',
    width: 30,
  },
  circleDone: {
    width: 20,
    height: 20,
    borderRadius: 10,
    backgroundColor: theme.colors.primary,
    justifyContent: 'center',
    alignItems: 'center',
    zIndex: 2,
  },
  checkMark: {
    color: '#fff',
    fontSize: 12,
    fontWeight: 'bold',
  },
  circlePending: {
    width: 12,
    height: 12,
    borderRadius: 6,
    backgroundColor: theme.colors.border,
    zIndex: 2,
    marginTop: 4,
  },
  line: {
    width: 2,
    flex: 1,
    backgroundColor: theme.colors.border,
    marginVertical: 4,
  },
  lineDone: {
    backgroundColor: theme.colors.primary,
  },
  textColumn: {
    flex: 1,
    paddingLeft: 10,
    paddingBottom: 20, // space for the line
    justifyContent: 'flex-start',
  },
  stepText: {
    fontSize: 14,
    fontWeight: '600',
  },
  textActive: {
    color: theme.colors.text,
  },
  textPending: {
    color: theme.colors.textMuted,
  },
  detailText: {
    fontSize: 12,
    color: theme.colors.textMuted,
    marginTop: 4,
  }
});
