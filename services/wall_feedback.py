"""Time-based wall state machine. No model or image dependencies."""
import math
import time
from config import Config


class WallFeedback:
    def __init__(self, clock=None):
        self.clock = clock or time.monotonic
        self.reset()

    def reset(self):
        self.last_time = None
        self.ema_score = None
        self.state = 'UNKNOWN'
        self.candidate = None
        self.candidate_since = 0.0
        self.candidate_count = 0
        self.last_spoken = None
        self.last_spoken_at = float('-inf')
        self.last_spoken_priority = 0

    @staticmethod
    def priority(state):
        if state == 'CENTER_CLOSE':
            return 3
        if state in {'CENTER_FAR', 'CENTER_MEDIUM', 'LEFT_CLOSE', 'RIGHT_CLOSE', 'BOTH_CLOSE'}:
            return 2
        return 0

    def update(self, raw, now=None):
        now = self.clock() if now is None else now
        if self.last_time is not None and now - self.last_time > Config.WALL_STALE_SEC:
            self.reset()
        dt = 0.0 if self.last_time is None else max(0.0, now - self.last_time)
        self.last_time = now
        score = raw.get('geometry_score', raw['wall_score_raw'])
        alpha = 1.0 if self.ema_score is None else 1.0 - math.exp(-dt / max(0.001, Config.WALL_EMA_TAU_SEC))
        self.ema_score = score if self.ema_score is None else self.ema_score + alpha * (score - self.ema_score)

        # Hysteresis applies only while positive wall geometry remains present.
        threshold = Config.WALL_EXIT_SCORE_THRESHOLD if self.state.startswith('CENTER_') else Config.WALL_AHEAD_SCORE_THRESHOLD
        central = raw.get('ahead_geometry_valid', raw['wall_ahead_raw']) and self.ema_score >= threshold
        full_view = bool(raw.get('full_view_wall', False))
        urgent = raw['wall_ahead_raw'] and raw['proximity_raw'] == 'CLOSE' and full_view
        if central or urgent:
            boundary = raw.get('boundary_y_ratio', 0)
            proximity = 'CLOSE' if boundary >= .66 and full_view else 'MEDIUM' if boundary >= .49 else 'FAR'
            target = 'CENTER_' + proximity
        elif raw['direction_raw'] in {'LEFT', 'RIGHT', 'BOTH'}:
            target = raw['direction_raw'] + '_CLOSE'
        elif raw.get('path_observable', True):
            target = 'CLEAR'
        else:
            target = 'UNKNOWN'

        if target != self.candidate:
            self.candidate = target
            self.candidate_since = now
            self.candidate_count = 1
        else:
            self.candidate_count += 1

        duration = (Config.WALL_STOP_CONFIRM_SEC if target == 'CENTER_CLOSE' else
                    Config.WALL_CLEAR_CONFIRM_SEC if target == 'CLEAR' else Config.WALL_CONFIRM_SEC)
        # Do not retain STOP through hysteresis after full-view evidence is lost.
        if self.state == 'CENTER_CLOSE' and not full_view:
            self.state = 'CENTER_MEDIUM' if central else 'UNKNOWN'
        # Loss of evidence is explicitly unknown, never a false clear.
        if target == 'UNKNOWN':
            self.state = 'UNKNOWN'
        elif self.candidate_count >= 2 and now - self.candidate_since + 1e-9 >= duration:
            self.state = target

        direction, proximity = '', 'NONE'
        if '_' in self.state:
            direction, proximity = self.state.split('_', 1)
        priority = self.priority(self.state)
        return {
            'wall_ahead': direction == 'CENTER',
            'side_close': direction in {'LEFT', 'RIGHT', 'BOTH'},
            'direction': direction,
            'proximity': proximity if self.state != 'UNKNOWN' else 'UNKNOWN',
            'wall_score': round(float(self.ema_score), 3),
            'feedback_state': self.state,
            'decision_known': self.state != 'UNKNOWN',
            'pending_hazard': self.priority(target) > 0 or bool(raw['wall_ahead_raw']),
            'priority': priority,
        }

    def speech(self, decision, now=None):
        now = self.clock() if now is None else now
        state = decision['feedback_state']
        texts = {
            'CENTER_FAR': 'Wall ahead.',
            'CENTER_MEDIUM': 'Wall ahead. Slow down.',
            'CENTER_CLOSE': 'Stop. Wall ahead.',
            'LEFT_CLOSE': 'Wall close on the left.',
            'RIGHT_CLOSE': 'Wall close on the right.',
            'BOTH_CLOSE': 'Walls close on both sides. Slow down.',
        }
        text = texts.get(state)
        if not text:
            if state == 'CLEAR':
                self.last_spoken = None
                self.last_spoken_priority = 0
            return False, None
        elapsed = now - self.last_spoken_at
        priority = decision['priority']
        urgent_escalation = priority == 3 and self.last_spoken_priority < 3
        changed = text != self.last_spoken
        reminder = Config.WALL_REMINDER_SEC > 0 and elapsed >= Config.WALL_REMINDER_SEC
        if urgent_escalation or ((changed or reminder) and elapsed >= Config.WALL_ALERT_COOLDOWN_SEC):
            self.last_spoken, self.last_spoken_at = text, now
            self.last_spoken_priority = priority
            return True, text
        return False, None
