"""Runs the conversation engine (``src/core/engine``) inside the LiveKit worker.

``BOOKING_CORE`` picks who drives a booking turn:

* ``legacy`` - BookingTask and the LLM, as before. This package is not loaded.
* ``shadow`` - the engine also reads every turn, silently; it logs where it differs from
  the legacy draft and never speaks, publishes or books.
* ``core``   - the engine drives the call; the LLM keeps only post-booking support.
"""
