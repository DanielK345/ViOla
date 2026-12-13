import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import App from './App.tsx';
import './index.css';
// MapLibre positions its markers, popups and controls from its own stylesheet.
// Without it the pins are not absolutely positioned at all: «Đón» and «Đến»
// leave their coordinates and stack in the corner of the map, which reads as
// the map having lost the addresses. web-v1 has always imported it.
import 'maplibre-gl/dist/maplibre-gl.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
