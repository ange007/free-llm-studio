# -*- coding: utf-8 -*-
"""Take Leaflet off the first paint of every page in both apps.

`universal-table/components/Details.vue` imported `vue2-leaflet` and `leaflet` at module scope. The module
lives in `@foundation/app-widgets`, which the build groups into the `foundation` chunk, and that chunk is in
the entry's static graph - so the marketing landing of vicus downloaded 182 KB of mapping library (plus its
CSS) to show text. Measured 2026-09-07 from the built manifest: `vendor-maps-*.js` 181.69 KB is a **static**
import of the entry.

The map is now five async components. Leaflet arrives when a details panel with coordinates is actually
opened, which is where it was always needed.

Two things fixed on the way, both in the same six lines:

* the marker icons were assigned as **Promises**: `iconUrl: import('leaflet/dist/images/marker-icon.png')`
  gives `Icon.Default` a `Promise` where a URL string belongs, so a default marker never got its own image.
  The awaited `.default` is the URL Vite emits.
* the `Icon.Default` patch ran at import time, i.e. on the landing too. It now runs once, on first use.
"""
import io

PATH = ("/opt/data/cloud/mega/Domains/libs/@foundation/app-widgets/universal-table/components/Details.vue")
text = io.open(PATH, encoding="utf-8").read()

OLD = """import { LMap, LTileLayer, LMarker, LCircle, LPolygon } from 'vue2-leaflet';
import { Icon } from 'leaflet';
import 'leaflet/dist/leaflet.css';
import storeMixin from "@/mixins/store";

// eslint-disable-next-line no-underscore-dangle
delete (Icon.Default.prototype as unknown as { _getIconUrl?: unknown })._getIconUrl
Icon.Default.mergeOptions({
    iconRetinaUrl: import('leaflet/dist/images/marker-icon-2x.png') as unknown as string,
    iconUrl: import('leaflet/dist/images/marker-icon.png') as unknown as string,
    shadowUrl: import('leaflet/dist/images/marker-shadow.png') as unknown as string,
})
/* eslint-disable global-require */
"""

NEW = """import storeMixin from "@/mixins/store";

// Leaflet is loaded on first use, not on import. This component belongs to `app-widgets`, which the apps
// group into one chunk that the entry imports statically - so a module-scope `import 'leaflet'` put 182 KB
// of mapping library and its CSS on every page, including a marketing landing that shows no map at all
// (measured 2026-09-07: `vendor-maps-*.js` 181.69 KB, a static import of the entry).
let markersPrepared = false;

const prepareMarkers = async () => {
    if (markersPrepared) {
        return;
    }
    markersPrepared = true;

    const [{ Icon }, retina, icon, shadow] = await Promise.all([
        import('leaflet'),
        import('leaflet/dist/images/marker-icon-2x.png'),
        import('leaflet/dist/images/marker-icon.png'),
        import('leaflet/dist/images/marker-shadow.png'),
    ]);
    await import('leaflet/dist/leaflet.css');

    // eslint-disable-next-line no-underscore-dangle
    delete (Icon.Default.prototype as unknown as { _getIconUrl?: unknown })._getIconUrl;
    // `.default` is the URL Vite emits for the asset. The previous code passed the `import()` Promise
    // itself, so a default marker was pointed at "[object Promise]" and never drew its own image.
    Icon.Default.mergeOptions({
        iconRetinaUrl: retina.default,
        iconUrl: icon.default,
        shadowUrl: shadow.default,
    });
};

const leafletComponent = (name: 'LMap' | 'LTileLayer' | 'LMarker' | 'LCircle' | 'LPolygon') => () =>
    prepareMarkers().then(() => import('vue2-leaflet')).then((module) => module[name]);
"""

OLD_COMPONENTS = """        LMap,
        LTileLayer,
        LMarker,
        LCircle,
        LPolygon,
    },"""

NEW_COMPONENTS = """        LMap: leafletComponent('LMap'),
        LTileLayer: leafletComponent('LTileLayer'),
        LMarker: leafletComponent('LMarker'),
        LCircle: leafletComponent('LCircle'),
        LPolygon: leafletComponent('LPolygon'),
    },"""

for old, new, what in ((OLD, NEW, "the imports"), (OLD_COMPONENTS, NEW_COMPONENTS, "the component list")):
    if old not in text:
        raise SystemExit("  [!!] %s is not what this patch expects - nothing changed" % what)
    text = text.replace(old, new, 1)

io.open(PATH + ".bak-lazyleaflet", "w", encoding="utf-8").write(io.open(PATH, encoding="utf-8").read())
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  Details.vue: the map is five async components now")
