# Lily’s Squishy’s!

A 3D squishy toy maker. Pick a shape and colours, decorate it with eyes, ears, hats and bow ties, then squish it. Pick a background too: holiday scenes and accessories appear on their own days.

- `index.html` is the whole game. It loads [three.js](https://threejs.org) and a font from the internet.
- `photo.js` turns a photo into a squishy: it cuts out what’s inside a drawn ring and puffs it up. Photos are kept in the browser and never sent anywhere.
- `bg/` has each background: the full picture, a small one for its button, and a view all round it that lights the squishy.
- `scenes/render.py` makes those pictures with Blender (`pip install bpy`).

To try it on a computer, run `python3 -m http.server` in this folder and open http://localhost:8000. Opened straight from the file, it still works, but without the backgrounds’ lighting.
