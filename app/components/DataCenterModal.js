import React, { useState } from 'react';
import { View, Text, StyleSheet, Modal, TouchableOpacity, ActivityIndicator, Platform } from 'react-native';
import { theme } from '../theme';

export default function DataCenterModal({ visible, onClose, onUploadSuccess }) {
  const [isUploading, setIsUploading] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');

  const handleFileUpload = async () => {
    // Web only fallback for file picking, in native we would use expo-document-picker
    if (Platform.OS === 'web') {
      const input = document.createElement('input');
      input.type = 'file';
      input.accept = '.geojson,.zip,.kml';
      input.onchange = async (e) => {
        const file = e.target.files[0];
        if (!file) return;

        setIsUploading(true);
        setStatusMsg(`Uploading ${file.name}...`);

        const formData = new FormData();
        formData.append('file', file);
        formData.append('target_layer', 'cadastral_parcels');

        try {
          const res = await fetch('http://10.131.128.192:8000/api/db/upload', {
            method: 'POST',
            body: formData,
          });
          const result = await res.json();
          if (res.ok) {
            setStatusMsg(`Success: ${result.message}`);
            if (onClose) setTimeout(onClose, 1500);
            if (onUploadSuccess) onUploadSuccess();
          } else {
            setStatusMsg(`Error: ${result.detail}`);
          }
        } catch (error) {
          setStatusMsg(`Upload failed: ${error.message}`);
        } finally {
          setIsUploading(false);
        }
      };
      input.click();
    } else {
      setStatusMsg('File upload is currently only supported on Web version.');
    }
  };

  return (
    <Modal
      animationType="slide"
      transparent={true}
      visible={visible}
      onRequestClose={onClose}
    >
      <View style={styles.centeredView}>
        <View style={styles.modalView}>
          <View style={styles.header}>
            <Text style={styles.modalTitle}>📦 資料中心 (PostGIS)</Text>
            <TouchableOpacity onPress={onClose} style={styles.closeButton}>
              <Text style={styles.closeButtonText}>✕</Text>
            </TouchableOpacity>
          </View>

          <Text style={styles.description}>
            上傳空間資料 (GeoJSON, SHP ZIP, KML) 並匯入 PostGIS 空間資料庫
          </Text>

          <View style={styles.uploadBox}>
            <TouchableOpacity
              style={[styles.uploadButton, isUploading && {opacity: 0.5}]}
              onPress={handleFileUpload}
              disabled={isUploading}
            >
              {isUploading ? (
                <ActivityIndicator color="#fff" />
              ) : (
                <Text style={styles.uploadButtonText}>選擇並上傳檔案</Text>
              )}
            </TouchableOpacity>
            {statusMsg ? <Text style={styles.statusText}>{statusMsg}</Text> : null}
          </View>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  centeredView: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: 'rgba(0,0,0,0.5)'
  },
  modalView: {
    width: '80%',
    maxWidth: 500,
    backgroundColor: '#1E1E1E',
    borderRadius: 20,
    padding: 24,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.25,
    shadowRadius: 10,
    elevation: 5
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 16
  },
  modalTitle: {
    fontSize: 20,
    fontWeight: 'bold',
    color: '#FFF',
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined
  },
  closeButton: {
    padding: 8
  },
  closeButtonText: {
    fontSize: 20,
    color: '#888'
  },
  description: {
    color: '#CCC',
    marginBottom: 20,
    lineHeight: 22
  },
  uploadBox: {
    backgroundColor: 'rgba(255,255,255,0.05)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.1)',
    borderRadius: 12,
    padding: 24,
    alignItems: 'center',
    justifyContent: 'center'
  },
  uploadButton: {
    backgroundColor: theme.colors.primary,
    paddingHorizontal: 24,
    paddingVertical: 12,
    borderRadius: 8,
    flexDirection: 'row',
    alignItems: 'center'
  },
  uploadButtonText: {
    color: '#FFF',
    fontWeight: 'bold',
    fontSize: 16
  },
  statusText: {
    marginTop: 16,
    color: '#4ADE80',
    textAlign: 'center'
  }
});
