import React from 'react';
import { View, Text, StyleSheet, Platform, Dimensions } from 'react-native';
import { LineChart } from 'react-native-chart-kit';
import { theme } from '../theme';

export default function ChartCard({ title }) {
  // Determine width based on platform to fit nicely in the web phone frame or actual mobile
  const screenWidth = Platform.OS === 'web' ? 330 : Dimensions.get('window').width - 80;
  
  return (
    <View style={styles.card}>
      <Text style={styles.title}>{title}</Text>
      <LineChart
        data={{
          labels: ["Jan", "Feb", "Mar", "Apr", "May", "Jun"],
          datasets: [
            {
              data: [0.2, 0.45, 0.28, 0.80, 0.99, 0.43]
            }
          ]
        }}
        width={screenWidth}
        height={180}
        chartConfig={{
          backgroundColor: 'transparent',
          backgroundGradientFrom: theme.colors.surface,
          backgroundGradientTo: theme.colors.surface,
          decimalPlaces: 2,
          color: (opacity = 1) => `rgba(35, 134, 54, ${opacity})`, // theme.colors.primary
          labelColor: (opacity = 1) => `rgba(139, 148, 158, ${opacity})`, // theme.colors.textMuted
          style: {
            borderRadius: 16
          },
          propsForDots: {
            r: "4",
            strokeWidth: "2",
            stroke: theme.colors.primaryDark
          }
        }}
        bezier
        style={{
          marginVertical: 8,
          borderRadius: 8
        }}
      />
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
    alignItems: 'center',
  },
  title: {
    color: theme.colors.text,
    fontSize: 16,
    fontWeight: 'bold',
    marginBottom: 8,
    alignSelf: 'flex-start'
  }
});
