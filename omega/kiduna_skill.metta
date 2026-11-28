(= (loadOmegaPlugin)
   (add-skill kiduna "Use the fixed Kiduna bridge operation with one JSON object; never arbitrary HTTP, recipients or approval" (json_object)))

(= (kiduna $request)
   (py-call (kiduna_plugin.dispatch $request)))
