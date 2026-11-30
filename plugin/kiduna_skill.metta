; Kimega job commands (see boundary.py: the provider checks every command first).
(= (loadOmegaPlugin)
   (progn (add-skill kiduna "Return the task's one result: JSON with exactly text and source_refs; it ends the task" (result))
          (add-skill weigh "Weigh evidence with the logic engine: one |- or |~ expression over statements with (stv frequency confidence)" (expression))))

(= (kiduna $request)
   (py-call (kiduna_plugin.dispatch $request)))

; The engine's own answer is recorded for the person to see, then returned to the model.
(= (weigh $str)
   (let $code (sread $str)
        (py-call (kiduna_plugin.record_weigh $str (repr (swrite (collapse (eval $code))))))))
