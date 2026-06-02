import React, { forwardRef, useImperativeHandle, useRef, useEffect } from 'react';
import { View, StyleSheet, Platform } from 'react-native';
import { WebView } from 'react-native-webview';

const TerraMap = forwardRef(({ geojsonLayers, onPolygonDrawn, uploadTimestamp }, ref) => {
  const iframeRef = useRef(null);
  const webviewRef = useRef(null);

  useImperativeHandle(ref, () => ({
    startDrawing: () => {
      if (Platform.OS === 'web' && iframeRef.current) {
        iframeRef.current.contentWindow.postMessage('START_DRAW', '*');
      } else if (webviewRef.current) {
        webviewRef.current.injectJavaScript(`new L.Draw.Polygon(map, drawControl.options.draw.polygon).enable(); true;`);
      }
    },
    clearDrawing: () => {
      if (Platform.OS === 'web' && iframeRef.current) {
        iframeRef.current.contentWindow.postMessage('CLEAR_DRAW', '*');
      } else if (webviewRef.current) {
        webviewRef.current.injectJavaScript(`drawnItems.clearLayers(); true;`);
      }
    },
    flyTo: (lat, lon, zoom = 16) => {
      if (Platform.OS === 'web' && iframeRef.current) {
        iframeRef.current.contentWindow.postMessage({ type: 'FLY_TO', lat, lon, zoom }, '*');
      } else if (webviewRef.current) {
        webviewRef.current.injectJavaScript(`map.flyTo([${lat}, ${lon}], ${zoom}); true;`);
      }
    }
  }));

  const mapHTML = `
    <!DOCTYPE html>
    <html>
      <head>
        <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
        <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet.draw/1.0.4/leaflet.draw.css" />
        <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
        <script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet.draw/1.0.4/leaflet.draw.js"></script>
        <style>
          body { padding: 0; margin: 0; background-color: #0D1117; }
          #map { height: 100vh; width: 100vw; }
          .polygon-shadow {
             filter: drop-shadow(0px 8px 16px rgba(0,0,0,0.8));
          }
          /* Hide the default leaflet draw toolbar because we use our own UI buttons */
          .leaflet-draw-toolbar { display: none !important; }
        </style>
      </head>
      <body>
        <div id="map"></div>
        <script>
          const map = L.map('map', { zoomControl: false, attributionControl: false }).setView([24.1477, 120.6736], 15);
          L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
            maxZoom: 19
          }).addTo(map);
          
          // Render any passed GeoJSON layers with high-contrast styles
          const layers = ${JSON.stringify(geojsonLayers || [])};
          layers.forEach(layer => {
             L.geoJSON(layer.data, {
                style: {
                    color: '#ffffff', // High contrast white border
                    weight: 2,
                    fillColor: layer.color || '#3388ff',
                    fillOpacity: 0.4, // Increased fill opacity for visibility
                    className: 'polygon-shadow'
                }
             }).addTo(map);
          });

          // Dynamic PostGIS Layer
          var postgisLayer = L.geoJSON(null, {
             style: {
                 color: '#facc15', // Yellow border for cadastral
                 weight: 1.5,
                 fillColor: '#fef08a',
                 fillOpacity: 0.1,
             }
          }).addTo(map);

          async function fetchBBoxData() {
              const bounds = map.getBounds();
              try {
                  const response = await fetch('http://10.131.128.192:8000/api/db/query_bbox', {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({
                          west: bounds.getWest(),
                          south: bounds.getSouth(),
                          east: bounds.getEast(),
                          north: bounds.getNorth(),
                          layer: 'cadastral_parcels'
                      })
                  });
                  if (response.ok) {
                      const geojsonData = await response.json();
                      postgisLayer.clearLayers();
                      postgisLayer.addData(geojsonData);
                  }
              } catch (e) {
                  console.log("Failed to fetch BBox data:", e);
              }
          }

          map.on('moveend', fetchBBoxData);
          // Initial fetch
          setTimeout(fetchBBoxData, 500);

          // Draw Tools Setup
          var drawnItems = new L.FeatureGroup();
          map.addLayer(drawnItems);
          var drawControl = new L.Control.Draw({
              edit: { featureGroup: drawnItems },
              draw: {
                  polygon: {
                      shapeOptions: { color: '#10B981', weight: 3, fillOpacity: 0.5 }
                  },
                  polyline: false, rectangle: false, circle: false, marker: false, circlemarker: false
              }
          });
          map.addControl(drawControl);

          map.on(L.Draw.Event.CREATED, function (event) {
              var layer = event.layer;
              drawnItems.addLayer(layer);
              var geojson = layer.toGeoJSON();
              var message = JSON.stringify({ type: 'DRAWN_POLYGON', data: geojson });
              
              if (window.ReactNativeWebView) {
                  window.ReactNativeWebView.postMessage(message);
              } else if (window.parent) {
                  window.parent.postMessage(message, '*');
              }
          });

          window.addEventListener('message', function (event) {
              if (event.data === 'START_DRAW') {
                  if (window.currentDraw) window.currentDraw.disable();
                  window.currentDraw = new L.Draw.Polygon(map, drawControl.options.draw.polygon);
                  window.currentDraw.enable();
              } else if (event.data === 'CLEAR_DRAW') {
                  if (window.currentDraw) window.currentDraw.disable();
                  drawnItems.clearLayers();
              } else if (event.data === 'REFRESH_DATA') {
                  fetchBBoxData();
              } else if (event.data && event.data.type === 'FLY_TO') {
                  map.flyTo([event.data.lat, event.data.lon], event.data.zoom);
              }
          });
        </script>
      </body>
    </html>
  `;

  useEffect(() => {
    if (Platform.OS === 'web') {
      const listener = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === 'DRAWN_POLYGON' && onPolygonDrawn) {
             onPolygonDrawn(msg.data);
          }
        } catch(e){}
      };
      window.addEventListener('message', listener);
      return () => window.removeEventListener('message', listener);
    }
  }, [onPolygonDrawn]);

  useEffect(() => {
    // When uploadTimestamp changes, tell the iframe/webview to refresh data
    if (Platform.OS === 'web' && iframeRef.current) {
        iframeRef.current.contentWindow.postMessage('REFRESH_DATA', '*');
    } else if (webviewRef.current) {
        webviewRef.current.injectJavaScript(`fetchBBoxData(); true;`);
    }
  }, [uploadTimestamp]);

  const handleMessage = (event) => {
    try {
      const msg = JSON.parse(event.nativeEvent.data);
      if (msg.type === 'DRAWN_POLYGON' && onPolygonDrawn) {
         onPolygonDrawn(msg.data);
      }
    } catch(e){}
  };

  return (
    <View style={styles.container}>
      {Platform.OS === 'web' ? (
        <iframe 
          ref={iframeRef}
          srcDoc={mapHTML} 
          style={{ width: '100%', height: '100%', border: 'none' }} 
        />
      ) : (
        <WebView 
          ref={webviewRef}
          originWhitelist={['*']}
          source={{ html: mapHTML }}
          style={styles.map}
          scrollEnabled={false}
          onMessage={handleMessage}
        />
      )}
    </View>
  );
});

export default TerraMap;

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#0D1117',
  },
  map: {
    flex: 1,
  }
});
