export type MapTiles = {
  tiles: string[];
  attribution: string;
  tileSize?: number;
  maxZoom?: number;
};

/**
 * Development basemap only. OSM's public tile servers and CARTO's free tiles are not licensed for production
 * traffic; the host app supplies its own tiles through `VITE_MAP_TILE_URL` or the widget `tiles` prop.
 */
export const DEV_TILES: MapTiles = {
  tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
  attribution: "© OpenStreetMap contributors",
  tileSize: 256,
  maxZoom: 19,
};

export function tilesFromEnv(env: Record<string, string | undefined>): MapTiles {
  const url = env.VITE_MAP_TILE_URL?.trim();
  if (!url) return DEV_TILES;
  return {
    tiles: url.split(",").map((part) => part.trim()).filter(Boolean),
    attribution: env.VITE_MAP_ATTRIBUTION?.trim() || "",
    tileSize: Number(env.VITE_MAP_TILE_SIZE) || 256,
    maxZoom: Number(env.VITE_MAP_MAX_ZOOM) || 19,
  };
}
