import json
import math
import os
import random
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from flask import Flask, Response, jsonify, request

app = Flask(__name__)


class VoltConfig:
    WORLD_UNIT: float = 48.0
    BASE_SPEED: float = 490.0
    GRAVITY: float = 2950.0
    JUMP_VEL: float = -805.0
    DOUBLE_JUMP_VEL: float = -710.0
    DASH_IMPULSE_VX: float = 280.0
    DASH_DURATION: float = 0.22
    PULSE_RADIUS: float = 175.0
    PULSE_COOLDOWN: float = 0.65
    ENERGY_MAX: float = 100.0
    ENERGY_PULSE_COST: float = 25.0
    ENERGY_GAIN_CORE: float = 20.0
    ENERGY_GAIN_BREAK: float = 15.0
    ENERGY_REGEN_PER_SEC: float = 7.5
    SHIELD_DURATION: float = 4.5
    OVERDRIVE_DURATION: float = 5.0
    OVERDRIVE_SPEED_MULT: float = 1.24
    FLOOR_RATIO: float = 0.19
    FLOOR_MIN_PX: float = 96.0
    CEILING_MIN_Y: float = 16.0
    MAX_DT: float = 0.05
    MAX_PARTICLES: int = 720
    MAX_TRAIL: int = 160
    MAX_SHOCKWAVES: int = 24


class Vec2:
    __slots__ = ("x", "y")

    def __init__(self, x: float = 0.0, y: float = 0.0):
        self.x = float(x)
        self.y = float(y)

    def copy(self) -> "Vec2":
        return Vec2(self.x, self.y)

    def add(self, dx: float, dy: float) -> "Vec2":
        self.x += float(dx)
        self.y += float(dy)
        return self

    def scale(self, s: float) -> "Vec2":
        self.x *= float(s)
        self.y *= float(s)
        return self

    def length(self) -> float:
        return math.hypot(self.x, self.y)

    def distance_to(self, other: "Vec2") -> float:
        return math.hypot(self.x - other.x, self.y - other.y)

    def to_dict(self) -> Dict[str, float]:
        return {"x": round(self.x, 3), "y": round(self.y, 3)}


class HitBox:
    __slots__ = ("x", "y", "w", "h")

    def __init__(self, x: float, y: float, w: float, h: float):
        self.x = float(x)
        self.y = float(y)
        self.w = float(w)
        self.h = float(h)

    @property
    def left(self) -> float:
        return self.x

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def top(self) -> float:
        return self.y

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def center_x(self) -> float:
        return self.x + (self.w * 0.5)

    @property
    def center_y(self) -> float:
        return self.y + (self.h * 0.5)

    def intersects(self, other: "HitBox") -> bool:
        return (
            self.right > other.left
            and self.left < other.right
            and self.bottom > other.top
            and self.top < other.bottom
        )

    def to_dict(self) -> Dict[str, float]:
        return {
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "w": round(self.w, 2),
            "h": round(self.h, 2),
        }


class SparkParticle:
    def __init__(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        size: float,
        color: str,
        ttl: float = 0.46,
        gravity_scale: float = 0.65,
        shape: str = "shard",
    ):
        self.x = float(x)
        self.y = float(y)
        self.vx = float(vx)
        self.vy = float(vy)
        self.size = float(size)
        self.color = str(color)
        self.remaining = float(ttl)
        self.total_ttl = max(0.04, float(ttl))
        self.gravity_scale = float(gravity_scale)
        self.shape = str(shape)
        self.angle = random.uniform(0.0, math.tau)
        self.spin = random.uniform(-12.0, 12.0)

    def update(self, dt: float) -> bool:
        self.remaining -= dt
        if self.remaining <= 0.0:
            return False
        self.vy += VoltConfig.GRAVITY * self.gravity_scale * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.angle += self.spin * dt
        return True

    def alpha(self) -> float:
        return max(0.0, min(1.0, self.remaining / self.total_ttl))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "size": round(self.size, 2),
            "color": self.color,
            "alpha": round(self.alpha(), 3),
            "angle": round(self.angle, 3),
            "shape": self.shape,
        }


class ShockwaveRing:
    def __init__(self, x: float, y: float, max_radius: float, color: str, ttl: float = 0.34):
        self.x = float(x)
        self.y = float(y)
        self.max_radius = float(max_radius)
        self.color = str(color)
        self.age = 0.0
        self.ttl = max(0.05, float(ttl))

    def update(self, dt: float) -> bool:
        self.age += dt
        return self.age < self.ttl

    def progress(self) -> float:
        return max(0.0, min(1.0, self.age / self.ttl))

    def to_dict(self) -> Dict[str, Any]:
        p = self.progress()
        return {
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "radius": round(16.0 + (self.max_radius - 16.0) * p, 2),
            "alpha": round(1.0 - p, 3),
            "color": self.color,
        }


class TrailSpark:
    def __init__(self, x: float, y: float, size: float, color: str, ttl: float = 0.24):
        self.x = float(x)
        self.y = float(y)
        self.size = float(size)
        self.color = str(color)
        self.age = 0.0
        self.ttl = max(0.04, float(ttl))

    def update(self, dt: float) -> bool:
        self.age += dt
        return self.age < self.ttl

    def to_dict(self) -> Dict[str, Any]:
        return {
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "size": round(self.size, 2),
            "color": self.color,
            "alpha": round(max(0.0, 1.0 - (self.age / self.ttl)), 3),
        }


class SectorEntity:
    def __init__(
        self,
        entity_id: str,
        kind: str,
        x: float,
        row: float = 0.0,
        size: float = VoltConfig.WORLD_UNIT,
        value: int = 1,
        breakable: bool = False,
        pulse_sensitive: bool = False,
        cycle_period: float = 0.0,
    ):
        self.entity_id = str(entity_id)
        self.kind = str(kind)
        self.x = float(x)
        self.row = float(row)
        self.size = float(size)
        self.value = int(value)
        self.breakable = bool(breakable)
        self.pulse_sensitive = bool(pulse_sensitive)
        self.cycle_period = float(cycle_period)
        self.collected = False
        self.destroyed = False
        self.disabled_timer = 0.0
        self.phase = 0.0

    def top_y(self, floor_y: float) -> float:
        return floor_y - ((self.row + 1.0) * self.size)

    def center_y(self, floor_y: float) -> float:
        return floor_y - ((self.row + 0.5) * self.size)

    def is_hazard_active(self) -> bool:
        if self.destroyed or self.disabled_timer > 0.0:
            return False
        if self.kind == "surge_zone" and self.cycle_period > 0.0:
            norm = (self.phase % self.cycle_period) / self.cycle_period
            return norm >= 0.62
        return self.kind in ("laser_spike", "plasma_mine", "barrier_red", "surge_zone")

    def surge_warning_ratio(self) -> float:
        if self.kind != "surge_zone" or self.cycle_period <= 0.0:
            return 0.0
        norm = (self.phase % self.cycle_period) / self.cycle_period
        if norm < 0.35:
            return 0.0
        if norm < 0.62:
            return (norm - 0.35) / 0.27
        return 1.0

    def solid_box(self, floor_y: float) -> HitBox:
        return HitBox(self.x, self.top_y(floor_y), self.size, self.size)

    def hazard_box(self, floor_y: float) -> HitBox:
        top = self.top_y(floor_y)
        if self.kind == "laser_spike":
            ix = self.size * 0.25
            iy = self.size * 0.28
            return HitBox(self.x + ix, top + iy, self.size - (ix * 2.0), self.size - iy)
        if self.kind == "plasma_mine":
            inset = self.size * 0.18
            return HitBox(self.x + inset, top + inset, self.size - (inset * 2.0), self.size - (inset * 2.0))
        if self.kind == "surge_zone":
            return HitBox(self.x + 4.0, top - (self.size * 2.2), self.size - 8.0, self.size * 3.2)
        return HitBox(self.x, top, self.size, self.size)

    def update(self, dt: float) -> None:
        self.phase += dt
        if self.disabled_timer > 0.0:
            self.disabled_timer = max(0.0, self.disabled_timer - dt)

    def to_dict(self, floor_y: float) -> Dict[str, Any]:
        return {
            "id": self.entity_id,
            "kind": self.kind,
            "x": round(self.x, 2),
            "y": round(self.top_y(floor_y), 2),
            "row": round(self.row, 2),
            "size": round(self.size, 2),
            "value": self.value,
            "breakable": self.breakable,
            "pulse_sensitive": self.pulse_sensitive,
            "collected": self.collected,
            "destroyed": self.destroyed,
            "disabled": self.disabled_timer > 0.0,
            "hazard_active": self.is_hazard_active(),
            "surge_warning": round(self.surge_warning_ratio(), 3),
        }


class OperatorState:
    def __init__(self, x: float = 165.0, y: float = 320.0, size: float = 42.0):
        self.x = float(x)
        self.y = float(y)
        self.prev_y = float(y)
        self.vy = 0.0
        self.size = float(size)
        self.on_ground = False
        self.air_jumps_left = 1
        self.max_air_jumps = 1
        self.rotation = 0.0
        self.energy = 75.0
        self.max_energy = VoltConfig.ENERGY_MAX
        self.pulse_cd = 0.0
        self.dash_timer = 0.0
        self.shield_timer = 0.0
        self.overdrive_timer = 0.0
        self.multiplier = 1
        self.combo_streak = 0
        self.dead = False
        self.holding_jump = False
        self.hull_color = "#a3ff12"
        self.core_color = "#00f5d4"
        self.trail_color = "#00bbf9"
        self.skin_id = 1

    def hitbox(self, cam_x: float) -> HitBox:
        pad = self.size * 0.18
        return HitBox(
            cam_x + self.x + pad,
            self.y + pad,
            self.size - (pad * 2.0),
            self.size - (pad * 2.0),
        )

    def to_dict(self, cam_x: float) -> Dict[str, Any]:
        return {
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "world_x": round(cam_x + self.x, 2),
            "vy": round(self.vy, 2),
            "size": round(self.size, 2),
            "on_ground": self.on_ground,
            "air_jumps_left": self.air_jumps_left,
            "rotation": round(self.rotation, 4),
            "energy": round(self.energy, 1),
            "max_energy": round(self.max_energy, 1),
            "pulse_ready": self.pulse_cd <= 0.0 and self.energy >= VoltConfig.ENERGY_PULSE_COST,
            "pulse_cd": round(self.pulse_cd, 3),
            "dash_active": self.dash_timer > 0.0,
            "shield_active": self.shield_timer > 0.0,
            "shield_timer": round(self.shield_timer, 2),
            "overdrive_active": self.overdrive_timer > 0.0,
            "overdrive_timer": round(self.overdrive_timer, 2),
            "multiplier": self.multiplier,
            "combo_streak": self.combo_streak,
            "dead": self.dead,
            "hull_color": self.hull_color,
            "core_color": self.core_color,
            "trail_color": self.trail_color,
            "skin_id": self.skin_id,
        }


class SectorBoss:
    def __init__(self, name: str = "NÚCLEO CENTINELA", max_hp: int = 120):
        self.name = str(name)
        self.max_hp = int(max_hp)
        self.hp = int(max_hp)
        self.active = False
        self.defeated = False
        self.offset_x = 680.0
        self.y = 260.0
        self.bob_phase = 0.0
        self.attack_cd = 1.45
        self.projectiles: List[Dict[str, float]] = []

    def activate(self, floor_y: float) -> None:
        self.active = True
        self.defeated = False
        self.hp = self.max_hp
        self.y = floor_y - 140.0
        self.attack_cd = 1.2
        self.projectiles.clear()

    def take_pulse_damage(self, amount: int = 30) -> bool:
        if not self.active or self.defeated:
            return False
        self.hp = max(0, self.hp - int(amount))
        if self.hp <= 0:
            self.defeated = True
            self.active = False
            self.projectiles.clear()
            return True
        return False

    def update(self, dt: float, floor_y: float, cam_x: float, player_world_x: float) -> None:
        if not self.active or self.defeated:
            return
        self.bob_phase += dt * 3.1
        self.y = (floor_y - 145.0) + math.sin(self.bob_phase) * 46.0
        self.attack_cd -= dt
        if self.attack_cd <= 0.0:
            self.attack_cd = 1.35 if self.hp > (self.max_hp * 0.5) else 0.95
            spawn_wx = cam_x + self.offset_x
            self.projectiles.append({
                "x": spawn_wx,
                "y": self.y + 32.0,
                "vx": -420.0,
                "radius": 12.0,
            })

        kept: List[Dict[str, float]] = []
        for pr in self.projectiles:
            pr["x"] += pr["vx"] * dt
            if pr["x"] >= (player_world_x - 160.0):
                kept.append(pr)
        self.projectiles = kept

    def to_dict(self, cam_x: float) -> Dict[str, Any]:
        return {
            "name": self.name,
            "active": self.active,
            "defeated": self.defeated,
            "hp": self.hp,
            "max_hp": self.max_hp,
            "world_x": round(cam_x + self.offset_x, 2),
            "screen_x": round(self.offset_x, 2),
            "y": round(self.y, 2),
            "projectiles": list(self.projectiles),
        }


class VoltSectorMap:
    def __init__(
        self,
        sector_id: int,
        title: str,
        tier: str = "Operativo",
        bpm: int = 136,
        base_speed: float = VoltConfig.BASE_SPEED,
        sky_top: str = "#050b1e",
        sky_bottom: str = "#0d1b4c",
        accent: str = "#00f5d4",
        entities: Optional[List[SectorEntity]] = None,
        boss_trigger_x: float = 4200.0,
        end_x: float = 5200.0,
    ):
        self.sector_id = int(sector_id)
        self.title = str(title)
        self.tier = str(tier)
        self.bpm = int(bpm)
        self.base_speed = float(base_speed)
        self.sky_top = str(sky_top)
        self.sky_bottom = str(sky_bottom)
        self.accent = str(accent)
        self.entities: List[SectorEntity] = entities if entities is not None else []
        self.boss_trigger_x = float(boss_trigger_x)
        self.end_x = float(end_x)

    def reset_entities(self) -> None:
        for ent in self.entities:
            ent.collected = False
            ent.destroyed = False
            ent.disabled_timer = 0.0
            ent.phase = 0.0

    def meta(self) -> Dict[str, Any]:
        return {
            "id": self.sector_id,
            "title": self.title,
            "tier": self.tier,
            "bpm": self.bpm,
            "base_speed": round(self.base_speed, 1),
            "sky_top": self.sky_top,
            "sky_bottom": self.sky_bottom,
            "accent": self.accent,
            "boss_trigger_x": round(self.boss_trigger_x, 1),
            "end_x": round(self.end_x, 1),
            "entity_count": len(self.entities),
        }


class VoltRupturaCore:
    def __init__(self, width: float = 1280.0, height: float = 720.0):
        self.width = float(width)
        self.height = float(height)
        self.state = "menu"
        self.sector: Optional[VoltSectorMap] = None
        self.operator = OperatorState(x=165.0, y=self.floor_y() - 42.0, size=42.0)
        self.boss = SectorBoss()
        self.cam_x = 0.0
        self.score = 0
        self.best_score = 0
        self.cores_bank = 0
        self.sectors_cleared: List[int] = []
        self.progress_pct = 0
        self.attempt = 1
        self.particles: List[SparkParticle] = []
        self.trail: List[TrailSpark] = []
        self.shockwaves: List[ShockwaveRing] = []
        self.last_event = "boot_ready"
        self.clock = 0.0
        self._listeners: Dict[str, List[Callable[..., None]]] = {}

    def subscribe(self, topic: str, handler: Callable[..., None]) -> None:
        self._listeners.setdefault(topic, []).append(handler)

    def publish(self, topic: str, *args: Any, **kwargs: Any) -> None:
        for fn in self._listeners.get(topic, []):
            fn(*args, **kwargs)

    def floor_y(self) -> float:
        pad = max(VoltConfig.FLOOR_MIN_PX, self.height * VoltConfig.FLOOR_RATIO)
        return float(self.height - pad)

    def set_viewport(self, width: float, height: float) -> None:
        self.width = max(320.0, float(width))
        self.height = max(240.0, float(height))
        fy = self.floor_y()
        if self.operator.on_ground:
            self.operator.y = fy - self.operator.size

    def spawn_sparks(
        self,
        x: float,
        y: float,
        color: str,
        count: int = 14,
        speed_lo: float = 90.0,
        speed_hi: float = 320.0,
        ttl: float = 0.45,
    ) -> None:
        for _ in range(max(1, int(count))):
            if len(self.particles) >= VoltConfig.MAX_PARTICLES:
                self.particles.pop(0)
            theta = random.uniform(0.0, math.tau)
            vel = random.uniform(speed_lo, speed_hi)
            self.particles.append(
                SparkParticle(
                    x=x,
                    y=y,
                    vx=math.cos(theta) * vel,
                    vy=math.sin(theta) * vel - 70.0,
                    size=random.uniform(4.0, 9.0),
                    color=color,
                    ttl=ttl * random.uniform(0.75, 1.25),
                )
            )

    def spawn_shockwave(self, x: float, y: float, radius: float, color: str) -> None:
        if len(self.shockwaves) >= VoltConfig.MAX_SHOCKWAVES:
            self.shockwaves.pop(0)
        self.shockwaves.append(ShockwaveRing(x=x, y=y, max_radius=radius, color=color))

    def start_sector(self, sector: VoltSectorMap, reset_attempts: bool = True) -> None:
        self.sector = sector
        self.state = "playing"
        if reset_attempts:
            self.attempt = 1
        self.sector.reset_entities()
        self.reset_run()
        self.last_event = f"sector_start:{sector.sector_id}"
        self.publish("sector_start", sector)

    def reset_run(self) -> None:
        fy = self.floor_y()
        self.cam_x = 0.0
        self.score = 0
        self.progress_pct = 0
        self.operator.dead = False
        self.operator.holding_jump = False
        self.operator.x = min(185.0, max(95.0, self.width * 0.16))
        self.operator.y = fy - self.operator.size
        self.operator.prev_y = self.operator.y
        self.operator.vy = 0.0
        self.operator.on_ground = True
        self.operator.air_jumps_left = self.operator.max_air_jumps
        self.operator.rotation = 0.0
        self.operator.energy = 75.0
        self.operator.pulse_cd = 0.0
        self.operator.dash_timer = 0.0
        self.operator.shield_timer = 0.0
        self.operator.overdrive_timer = 0.0
        self.operator.multiplier = 1
        self.operator.combo_streak = 0
        self.boss = SectorBoss(name=f"CENTINELA S-{self.sector.sector_id if self.sector else 1}")
        self.particles.clear()
        self.trail.clear()
        self.shockwaves.clear()
        if self.sector:
            self.sector.reset_entities()

    def trigger_jump(self) -> bool:
        if self.state != "playing" or self.operator.dead:
            return False
        self.operator.holding_jump = True
        if self.operator.on_ground:
            self.operator.vy = VoltConfig.JUMP_VEL
            self.operator.on_ground = False
            self.operator.air_jumps_left = self.operator.max_air_jumps
            self.spawn_sparks(
                self.operator.x + (self.operator.size * 0.5),
                self.operator.y + self.operator.size,
                self.operator.hull_color,
                count=9,
                ttl=0.26,
            )
            self.last_event = "jump"
            self.publish("jump", "ground")
            return True
        if self.operator.air_jumps_left > 0:
            self.operator.vy = VoltConfig.DOUBLE_JUMP_VEL
            self.operator.air_jumps_left -= 1
            self.spawn_shockwave(
                self.operator.x + (self.operator.size * 0.5),
                self.operator.y + self.operator.size,
                64.0,
                self.operator.core_color,
            )
            self.last_event = "double_jump"
            self.publish("jump", "air")
            return True
        return False

    def release_jump(self) -> None:
        self.operator.holding_jump = False

    def trigger_pulse(self) -> bool:
        if self.state != "playing" or self.operator.dead:
            return False
        if self.operator.pulse_cd > 0.0 or self.operator.energy < VoltConfig.ENERGY_PULSE_COST:
            self.last_event = "pulse_no_energy"
            return False

        self.operator.energy = max(0.0, self.operator.energy - VoltConfig.ENERGY_PULSE_COST)
        self.operator.pulse_cd = VoltConfig.PULSE_COOLDOWN
        self.operator.dash_timer = VoltConfig.DASH_DURATION
        self.operator.vy = min(self.operator.vy, -190.0)

        px_screen = self.operator.x + (self.operator.size * 0.5)
        py_screen = self.operator.y + (self.operator.size * 0.5)
        world_cx = self.cam_x + px_screen
        self.spawn_shockwave(px_screen, py_screen, VoltConfig.PULSE_RADIUS, self.operator.core_color)
        self.spawn_sparks(px_screen, py_screen, self.operator.core_color, count=18, ttl=0.35)

        hits = 0
        if self.sector:
            fy = self.floor_y()
            for ent in self.sector.entities:
                if ent.destroyed:
                    continue
                ex = ent.x + (ent.size * 0.5)
                ey = ent.center_y(fy)
                if math.hypot(ex - world_cx, ey - py_screen) <= VoltConfig.PULSE_RADIUS:
                    if ent.breakable:
                        ent.destroyed = True
                        hits += 1
                        self.operator.energy = min(self.operator.max_energy, self.operator.energy + VoltConfig.ENERGY_GAIN_BREAK)
                        self.spawn_sparks(ex - self.cam_x, ey, "#ff2a6d", count=14)
                    elif ent.pulse_sensitive:
                        ent.disabled_timer = 2.6
                        hits += 1
                        self.spawn_sparks(ex - self.cam_x, ey, "#00f5d4", count=10)

        if self.boss.active and not self.boss.defeated:
            bx = self.cam_x + self.boss.offset_x + 42.0
            by = self.boss.y + 42.0
            if math.hypot(bx - world_cx, by - py_screen) <= (VoltConfig.PULSE_RADIUS + 65.0):
                defeated = self.boss.take_pulse_damage(30)
                hits += 1
                self.spawn_sparks(self.boss.offset_x + 42.0, by, "#ffd166", count=24)
                if defeated:
                    self.score += 1500 * self.operator.multiplier
                    self.last_event = "boss_destroyed"
                    self.publish("boss_destroyed", self.boss.name)

        if hits > 0:
            self.operator.combo_streak += hits
            self.operator.multiplier = min(8, 1 + (self.operator.combo_streak // 3))
            self.score += (120 * hits) * self.operator.multiplier
            self.last_event = f"pulse_hit:{hits}"
        else:
            self.last_event = "pulse_blast"
        self.publish("pulse", hits)
        return True

    def _register_combo_gain(self, base_points: int) -> None:
        self.operator.combo_streak += 1
        self.operator.multiplier = min(8, 1 + (self.operator.combo_streak // 3))
        self.score += base_points * self.operator.multiplier
        if self.score > self.best_score:
            self.best_score = self.score

    def _on_player_hit(self) -> None:
        if self.operator.dead:
            return
        if self.operator.shield_timer > 0.0:
            self.operator.shield_timer = 0.0
            self.operator.combo_streak = 0
            self.operator.multiplier = 1
            self.spawn_shockwave(
                self.operator.x + (self.operator.size * 0.5),
                self.operator.y + (self.operator.size * 0.5),
                120.0,
                "#ffd166",
            )
            self.last_event = "shield_absorbed"
            return

        self.operator.dead = True
        self.operator.holding_jump = False
        self.spawn_sparks(
            self.operator.x + (self.operator.size * 0.5),
            self.operator.y + (self.operator.size * 0.5),
            "#ff2a6d",
            count=32,
            speed_lo=120.0,
            speed_hi=420.0,
            ttl=0.72,
        )
        if self.score > self.best_score:
            self.best_score = self.score
        self.last_event = "operator_down"
        self.publish("crash", self.score)

    def _on_sector_complete(self) -> None:
        if self.operator.dead or self.sector is None:
            return
        self.operator.dead = True
        self.progress_pct = 100
        self.score += 1000 * self.operator.multiplier
        if self.score > self.best_score:
            self.best_score = self.score
        if self.sector.sector_id not in self.sectors_cleared:
            self.sectors_cleared.append(self.sector.sector_id)
        self.spawn_sparks(
            self.operator.x + (self.operator.size * 0.5),
            self.operator.y + (self.operator.size * 0.5),
            "#a3ff12",
            count=36,
            speed_lo=120.0,
            speed_hi=440.0,
            ttl=0.80,
        )
        self.last_event = "sector_cleared"
        self.publish("sector_cleared", self.sector.sector_id)

    def update(self, dt: float) -> None:
        clamped = max(0.0, min(VoltConfig.MAX_DT, float(dt)))
        self.clock += clamped
        self.particles = [p for p in self.particles if p.update(clamped)]
        self.trail = [t for t in self.trail if t.update(clamped)]
        self.shockwaves = [s for s in self.shockwaves if s.update(clamped)]

        if self.state != "playing" or self.sector is None or self.operator.dead:
            return

        fy = self.floor_y()
        op = self.operator
        op.pulse_cd = max(0.0, op.pulse_cd - clamped)
        op.dash_timer = max(0.0, op.dash_timer - clamped)
        op.shield_timer = max(0.0, op.shield_timer - clamped)
        op.overdrive_timer = max(0.0, op.overdrive_timer - clamped)
        op.energy = min(op.max_energy, op.energy + (VoltConfig.ENERGY_REGEN_PER_SEC * clamped))

        speed = self.sector.base_speed
        if op.overdrive_timer > 0.0:
            speed *= VoltConfig.OVERDRIVE_SPEED_MULT
        if op.dash_timer > 0.0:
            speed += VoltConfig.DASH_IMPULSE_VX

        self.cam_x += speed * clamped
        world_x = self.cam_x + op.x
        span = max(1.0, self.sector.end_x - 165.0)
        self.progress_pct = max(0, min(100, int(((world_x - 165.0) / span) * 100.0)))
        self.score += int((speed * clamped * 0.08) * op.multiplier)
        if self.score > self.best_score:
            self.best_score = self.score

        if not self.boss.active and not self.boss.defeated and world_x >= self.sector.boss_trigger_x:
            self.boss.activate(fy)
            self.last_event = "boss_engaged"
            self.publish("boss_engaged", self.boss.name)

        if world_x >= self.sector.end_x and not self.boss.active:
            self._on_sector_complete()
            return

        op.prev_y = op.y
        op.vy += VoltConfig.GRAVITY * clamped
        op.y += op.vy * clamped
        op.on_ground = False

        if op.y < VoltConfig.CEILING_MIN_Y:
            op.y = VoltConfig.CEILING_MIN_Y
            op.vy = 0.0

        if op.y + op.size >= fy:
            op.y = fy - op.size
            op.vy = 0.0
            op.on_ground = True
            op.air_jumps_left = op.max_air_jumps

        if not op.on_ground:
            op.rotation += 7.8 * clamped
        else:
            q = math.pi * 0.5
            op.rotation = round(op.rotation / q) * q

        if len(self.trail) >= VoltConfig.MAX_TRAIL:
            self.trail.pop(0)
        self.trail.append(
            TrailSpark(
                x=op.x + (op.size * 0.5),
                y=op.y + (op.size * 0.5),
                size=op.size * 0.62,
                color="#ffd166" if op.overdrive_timer > 0.0 else op.trail_color,
            )
        )

        self.boss.update(clamped, fy, self.cam_x, world_x)
        self._resolve_collisions(fy)

    def _resolve_collisions(self, fy: float) -> None:
        if self.sector is None:
            return
        op = self.operator
        p_box = op.hitbox(self.cam_x)

        for ent in self.sector.entities:
            ent.update(0.016)
            if ent.destroyed:
                continue
            if ent.x + ent.size * 3.0 < p_box.left - 140.0 or ent.x - ent.size * 3.0 > p_box.right + 900.0:
                continue

            k = ent.kind
            if k == "gold_core" and not ent.collected:
                cx = ent.x + (ent.size * 0.5)
                cy = ent.center_y(fy)
                if math.hypot(cx - p_box.center_x, cy - p_box.center_y) <= 44.0:
                    ent.collected = True
                    self.cores_bank += ent.value
                    op.energy = min(op.max_energy, op.energy + VoltConfig.ENERGY_GAIN_CORE)
                    self._register_combo_gain(100)
                    self.spawn_sparks(cx - self.cam_x, cy, "#ffd166", count=14)
                    self.last_event = "core_collected"

            elif k == "shield_cell" and not ent.collected:
                cx = ent.x + (ent.size * 0.5)
                cy = ent.center_y(fy)
                if math.hypot(cx - p_box.center_x, cy - p_box.center_y) <= 44.0:
                    ent.collected = True
                    op.shield_timer = VoltConfig.SHIELD_DURATION
                    self._register_combo_gain(150)
                    self.spawn_shockwave(cx - self.cam_x, cy, 85.0, "#00f5d4")
                    self.last_event = "shield_online"

            elif k == "overdrive_cell" and not ent.collected:
                cx = ent.x + (ent.size * 0.5)
                cy = ent.center_y(fy)
                if math.hypot(cx - p_box.center_x, cy - p_box.center_y) <= 44.0:
                    ent.collected = True
                    op.overdrive_timer = VoltConfig.OVERDRIVE_DURATION
                    op.energy = op.max_energy
                    self._register_combo_gain(200)
                    self.spawn_shockwave(cx - self.cam_x, cy, 110.0, "#a3ff12")
                    self.last_event = "overdrive_online"

            elif k == "jump_pad":
                pad_box = HitBox(ent.x + 4.0, ent.top_y(fy) + ent.size * 0.62, ent.size - 8.0, ent.size * 0.38)
                if p_box.intersects(pad_box):
                    op.vy = VoltConfig.JUMP_VEL * 1.28
                    op.on_ground = False
                    op.air_jumps_left = op.max_air_jumps
                    self.spawn_sparks(ent.x - self.cam_x + ent.size * 0.5, ent.top_y(fy) + ent.size, "#00f5d4", count=12)
                    self.last_event = "pad_boost"

            elif k == "platform":
                b_box = ent.solid_box(fy)
                if p_box.intersects(b_box):
                    if op.prev_y + op.size <= b_box.top + 18.0 and op.vy >= 0.0:
                        op.y = b_box.top - op.size
                        op.vy = 0.0
                        op.on_ground = True
                        op.air_jumps_left = op.max_air_jumps
                    else:
                        self._on_player_hit()
                        return

            elif ent.is_hazard_active():
                if p_box.intersects(ent.hazard_box(fy)):
                    self._on_player_hit()
                    return

        if self.boss.active and not self.boss.defeated:
            for pr in self.boss.projectiles:
                if math.hypot(pr["x"] - p_box.center_x, pr["y"] - p_box.center_y) <= (pr["radius"] + (op.size * 0.35)):
                    self._on_player_hit()
                    return

    def build_frame(self) -> Dict[str, Any]:
        fy = self.floor_y()
        visible_entities: List[Dict[str, Any]] = []
        if self.sector is not None:
            lo = self.cam_x - 180.0
            hi = self.cam_x + self.width + 180.0
            for ent in self.sector.entities:
                if not ent.destroyed and lo <= ent.x <= hi:
                    visible_entities.append(ent.to_dict(fy))

        return {
            "game": "VOLT: RUPTURA",
            "state": self.state,
            "viewport": {"w": self.width, "h": self.height, "floor_y": round(fy, 2)},
            "cam_x": round(self.cam_x, 2),
            "score": self.score,
            "best_score": self.best_score,
            "cores_bank": self.cores_bank,
            "sectors_cleared": list(self.sectors_cleared),
            "progress_pct": self.progress_pct,
            "attempt": self.attempt,
            "last_event": self.last_event,
            "sector": self.sector.meta() if self.sector else None,
            "operator": self.operator.to_dict(self.cam_x),
            "boss": self.boss.to_dict(self.cam_x),
            "entities": visible_entities,
            "trail": [t.to_dict() for t in self.trail],
            "shockwaves": [s.to_dict() for s in self.shockwaves],
            "particles": [p.to_dict() for p in self.particles],
        }


def build_default_sectors() -> List[VoltSectorMap]:
    specs = [
        (1, "Sector 01 · Red Perimetral", "Operativo", 132, 485.0, "#050b1e", "#0d1b4c", "#00f5d4", 3600.0, 4400.0),
        (2, "Sector 02 · Reactor Subterráneo", "Táctico", 140, 515.0, "#06142e", "#0f294a", "#00bbf9", 4100.0, 5000.0),
        (3, "Sector 03 · Torre de Sobrecarga", "Crítico", 150, 545.0, "#12072b", "#261052", "#ff2a6d", 4600.0, 5600.0),
        (4, "Sector 04 · Núcleo Abisal", "Extremo", 162, 580.0, "#1a0418", "#36092b", "#ffd166", 5200.0, 6300.0),
    ]
    sectors: List[VoltSectorMap] = []
    for sid, title, tier, bpm, spd, sky_t, sky_b, acc, boss_x, end_x in specs:
        ents: List[SectorEntity] = []
        cursor = 680.0
        idx = 0
        while cursor < boss_x - 320.0:
            pattern = (idx + sid) % 6
            if pattern == 0:
                ents.append(SectorEntity(f"s{sid}_e{idx}", "laser_spike", cursor, row=0.0, pulse_sensitive=True))
                ents.append(SectorEntity(f"s{sid}_c{idx}", "gold_core", cursor, row=1.6, value=1))
                cursor += 235.0
            elif pattern == 1:
                ents.append(SectorEntity(f"s{sid}_p{idx}", "platform", cursor, row=0.0))
                ents.append(SectorEntity(f"s{sid}_p{idx}b", "platform", cursor + 115.0, row=1.25))
                ents.append(SectorEntity(f"s{sid}_c{idx}", "gold_core", cursor + 115.0, row=2.35, value=2))
                cursor += 290.0
            elif pattern == 2:
                ents.append(SectorEntity(f"s{sid}_b{idx}", "barrier_red", cursor, row=0.0, breakable=True))
                ents.append(SectorEntity(f"s{sid}_b{idx}t", "barrier_red", cursor, row=1.0, breakable=True))
                cursor += 260.0
            elif pattern == 3:
                ents.append(SectorEntity(f"s{sid}_z{idx}", "surge_zone", cursor, row=0.0, cycle_period=2.4))
                ents.append(SectorEntity(f"s{sid}_c{idx}", "gold_core", cursor, row=1.4, value=2))
                cursor += 275.0
            elif pattern == 4:
                ents.append(SectorEntity(f"s{sid}_j{idx}", "jump_pad", cursor, row=0.0))
                ents.append(SectorEntity(f"s{sid}_m{idx}", "plasma_mine", cursor + 135.0, row=0.4, pulse_sensitive=True))
                cursor += 295.0
            else:
                pick = "shield_cell" if (idx % 2 == 0) else "overdrive_cell"
                ents.append(SectorEntity(f"s{sid}_pw{idx}", pick, cursor, row=1.1, value=1))
                cursor += 245.0
            idx += 1

        sectors.append(
            VoltSectorMap(
                sector_id=sid,
                title=title,
                tier=tier,
                bpm=bpm,
                base_speed=spd,
                sky_top=sky_t,
                sky_bottom=sky_b,
                accent=acc,
                entities=ents,
                boss_trigger_x=boss_x,
                end_x=end_x,
            )
        )
    return sectors


VOLT_SECTORS: List[VoltSectorMap] = build_default_sectors()
VOLT_GAME = VoltRupturaCore(width=1280.0, height=720.0)
VOLT_GAME.start_sector(VOLT_SECTORS[0], reset_attempts=True)


@app.route("/health")
def volt_health() -> Response:
    return jsonify({"status": "ok", "game": "VOLT: RUPTURA"})


@app.route("/api/volt/sectors")
def volt_sectors_api() -> Response:
    return jsonify({"sectors": [s.meta() for s in VOLT_SECTORS]})


@app.route("/api/volt/state")
def volt_state_api() -> Response:
    return jsonify(VOLT_GAME.build_frame())


@app.route("/api/volt/step", methods=["POST"])
def volt_step_api() -> Response:
    body = request.get_json(silent=True) or {}
    if "viewport_w" in body and "viewport_h" in body:
        VOLT_GAME.set_viewport(float(body["viewport_w"]), float(body["viewport_h"]))

    action = str(body.get("action", "")).strip()
    if action == "jump":
        VOLT_GAME.trigger_jump()
    elif action == "release_jump":
        VOLT_GAME.release_jump()
    elif action == "pulse":
        VOLT_GAME.trigger_pulse()
    elif action == "retry":
        VOLT_GAME.attempt += 1
        VOLT_GAME.reset_run()
    elif action == "select_sector":
        sid = int(body.get("sector_id", 1))
        chosen = next((s for s in VOLT_SECTORS if s.sector_id == sid), VOLT_SECTORS[0])
        VOLT_GAME.start_sector(chosen, reset_attempts=True)

    dt = float(body.get("dt", 1.0 / 60.0))
    VOLT_GAME.update(dt)
    return jsonify(VOLT_GAME.build_frame())


class VoltProgressionSave:
    def __init__(self, save_path: str = "volt_esg_save.json"):
        self.save_path = str(save_path)
        self.data: Dict[str, Any] = {
            "studio": "Exelsos y Studios Games",
            "game": "VOLT: RUPTURA",
            "best_score": 0,
            "total_cores": 0,
            "unlocked_sectors": [1],
            "cleared_sectors": [],
            "loadout": {
                "hull_color": "#a3ff12",
                "core_color": "#00f5d4",
                "trail_color": "#00bbf9",
                "pulse_level": 1,
                "shield_level": 1,
            },
            "palettes": [
                {"id": "volt_classic", "name": "Volt Clásico", "cost": 0, "hull": "#a3ff12", "core": "#00f5d4", "trail": "#00bbf9"},
                {"id": "solar_flare", "name": "Destello Solar", "cost": 15, "hull": "#ffd166", "core": "#ff7b00", "trail": "#ffea00"},
                {"id": "crimson_arc", "name": "Arco Carmesí", "cost": 30, "hull": "#ff2a6d", "core": "#ff758f", "trail": "#c9184a"},
                {"id": "hyper_violet", "name": "Pulso Violeta", "cost": 50, "hull": "#c084fc", "core": "#38bdf8", "trail": "#a855f7"},
            ],
        }
        self.load_from_disk()

    def load_from_disk(self) -> None:
        if not self.save_path or not os.path.exists(self.save_path):
            return
        try:
            with open(self.save_path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                for key, val in loaded.items():
                    if key == "loadout" and isinstance(val, dict):
                        self.data["loadout"].update(val)
                    elif key in self.data:
                        self.data[key] = val
        except Exception:
            pass

    def save_to_disk(self) -> None:
        if not self.save_path:
            return
        try:
            with open(self.save_path, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def sync_from_core(self, core: VoltRupturaCore) -> None:
        changed = False
        if core.best_score > int(self.data.get("best_score", 0)):
            self.data["best_score"] = int(core.best_score)
            changed = True
        if int(core.cores_bank) != int(self.data.get("total_cores", 0)):
            self.data["total_cores"] = int(core.cores_bank)
            changed = True
        for sid in core.sectors_cleared:
            if sid not in self.data["cleared_sectors"]:
                self.data["cleared_sectors"].append(sid)
                changed = True
            next_sid = int(sid) + 1
            if next_sid <= len(VOLT_SECTORS) and next_sid not in self.data["unlocked_sectors"]:
                self.data["unlocked_sectors"].append(next_sid)
                changed = True
        if changed:
            self.save_to_disk()

    def apply_loadout(self, core: VoltRupturaCore) -> None:
        lo = self.data.get("loadout", {})
        core.operator.hull_color = str(lo.get("hull_color", "#a3ff12"))
        core.operator.core_color = str(lo.get("core_color", "#00f5d4"))
        core.operator.trail_color = str(lo.get("trail_color", "#00bbf9"))
        p_lvl = max(1, int(lo.get("pulse_level", 1)))
        s_lvl = max(1, int(lo.get("shield_level", 1)))
        core.operator.max_energy = VoltConfig.ENERGY_MAX + ((p_lvl - 1) * 15.0)
        core.operator.energy = min(core.operator.max_energy, core.operator.energy)
        core.operator.max_air_jumps = 1 + (1 if s_lvl >= 3 else 0)

    def select_palette(self, palette_id: str, core: VoltRupturaCore) -> Dict[str, Any]:
        for pal in self.data.get("palettes", []):
            if pal.get("id") == palette_id:
                cost = int(pal.get("cost", 0))
                if self.data["total_cores"] >= cost or cost == 0:
                    self.data["loadout"]["hull_color"] = pal["hull"]
                    self.data["loadout"]["core_color"] = pal["core"]
                    self.data["loadout"]["trail_color"] = pal["trail"]
                    self.apply_loadout(core)
                    self.save_to_disk()
                    return {"ok": True, "selected": pal["id"], "save": self.data}
                return {"ok": False, "reason": "insufficient_cores", "required": cost}
        return {"ok": False, "reason": "palette_not_found"}

    def upgrade_stat(self, stat_name: str, core: VoltRupturaCore) -> Dict[str, Any]:
        key_map = {
            "pulse": ("pulse_level", 25),
            "shield": ("shield_level", 30),
        }
        if stat_name not in key_map:
            return {"ok": False, "reason": "invalid_stat"}
        field, base_cost = key_map[stat_name]
        cur_lvl = int(self.data["loadout"].get(field, 1))
        if cur_lvl >= 5:
            return {"ok": False, "reason": "max_level"}
        cost = base_cost * cur_lvl
        if self.data["total_cores"] < cost and core.cores_bank < cost:
            return {"ok": False, "reason": "insufficient_cores", "required": cost}
        if core.cores_bank >= cost:
            core.cores_bank -= cost
        self.data["total_cores"] = int(core.cores_bank)
        self.data["loadout"][field] = cur_lvl + 1
        self.apply_loadout(core)
        self.save_to_disk()
        return {"ok": True, "field": field, "level": cur_lvl + 1, "save": self.data}


class RhythmAudioProfile:
    BASE_NOTES_HZ = [
        220.00, 261.63, 329.63, 392.00,
        440.00, 392.00, 329.63, 293.66,
        246.94, 293.66, 369.99, 440.00,
        493.88, 440.00, 369.99, 329.63,
    ]

    @classmethod
    def build_track(cls, bpm: int = 136, multiplier: int = 1) -> Dict[str, Any]:
        safe_bpm = max(70, min(220, int(bpm)))
        step_sec = (60.0 / float(safe_bpm)) / 2.0
        pitch_shift = 2.0 ** (max(0, int(multiplier) - 1) * 0.04)
        notes = [
            {
                "idx": i,
                "freq": round(freq * pitch_shift, 2),
                "duration": round(step_sec * 0.80, 4),
                "wave": "sawtooth" if (i % 4 == 0) else "triangle",
            }
            for i, freq in enumerate(cls.BASE_NOTES_HZ)
        ]
        return {
            "bpm": safe_bpm,
            "step_sec": round(step_sec, 4),
            "multiplier": int(multiplier),
            "notes": notes,
        }


ESG_SAVE = VoltProgressionSave()
ESG_SAVE.apply_loadout(VOLT_GAME)


def _wire_esg_events() -> None:
    def _on_any_change(*_args: Any) -> None:
        ESG_SAVE.sync_from_core(VOLT_GAME)

    VOLT_GAME.subscribe("coin", _on_any_change)
    VOLT_GAME.subscribe("crash", _on_any_change)
    VOLT_GAME.subscribe("sector_cleared", _on_any_change)
    VOLT_GAME.subscribe("boss_destroyed", _on_any_change)


_wire_esg_events()


@app.route("/api/volt/profile")
def volt_profile_api() -> Response:
    ESG_SAVE.sync_from_core(VOLT_GAME)
    bpm = VOLT_GAME.sector.bpm if VOLT_GAME.sector else 136
    return jsonify({
        "profile": ESG_SAVE.data,
        "audio": RhythmAudioProfile.build_track(bpm=bpm, multiplier=VOLT_GAME.operator.multiplier),
    })


@app.route("/api/volt/workshop", methods=["POST"])
def volt_workshop_api() -> Response:
    body = request.get_json(silent=True) or {}
    op_type = str(body.get("op", "")).strip()
    if op_type == "palette":
        res = ESG_SAVE.select_palette(str(body.get("palette_id", "")), VOLT_GAME)
        return jsonify(res)
    if op_type == "upgrade":
        res = ESG_SAVE.upgrade_stat(str(body.get("stat", "")), VOLT_GAME)
        return jsonify(res)
    return jsonify({"ok": False, "reason": "unknown_op", "profile": ESG_SAVE.data})


@app.route("/")
def volt_esg_index() -> Response:
    initial_state = json.dumps(VOLT_GAME.build_frame())
    sectors_meta = json.dumps([s.meta() for s in VOLT_SECTORS])
    profile_json = json.dumps(ESG_SAVE.data)
    audio_json = json.dumps(RhythmAudioProfile.build_track())
    html_view = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>VOLT: RUPTURA · Exelsos y Studios Games</title>
  <style>
    * {{ box-sizing: border-box; user-select: none; -webkit-tap-highlight-color: transparent; }}
    html, body {{
      margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden;
      background: #050b1e; color: #ffffff;
      font-family: "Trebuchet MS", "Segoe UI", system-ui, sans-serif;
    }}
    #esg-root {{ position: relative; width: 100vw; height: 100vh; overflow: hidden; }}
    canvas#volt-canvas {{ display: block; width: 100%; height: 100%; touch-action: none; }}
    #rotate-overlay {{
      display: none; position: fixed; inset: 0; z-index: 60;
      background: rgba(5, 11, 30, 0.96);
      align-items: center; justify-content: center; text-align: center; padding: 24px;
    }}
    @media (orientation: portrait) and (max-width: 920px) {{
      #rotate-overlay.show {{ display: flex; }}
    }}
    #top-hud {{
      position: fixed; top: 8px; left: 10px; right: 10px; z-index: 20;
      display: flex; justify-content: space-between; align-items: center;
      gap: 8px; flex-wrap: wrap; pointer-events: none;
    }}
    .hud-group {{ display: flex; align-items: center; gap: 6px; flex-wrap: wrap; pointer-events: auto; }}
    .chip {{
      background: rgba(8, 18, 48, 0.88);
      border: 1.5px solid rgba(0, 245, 212, 0.45);
      border-radius: 999px; padding: 5px 11px;
      font-size: 11px; font-weight: 800; color: #ffffff;
    }}
    button.chip, select.chip {{ cursor: pointer; }}
    .meter-wrap {{
      width: 112px; height: 10px; border-radius: 999px;
      background: rgba(255, 255, 255, 0.14); overflow: hidden;
      border: 1px solid rgba(255,255,255,0.25); display: inline-block; vertical-align: middle;
    }}
    .meter-fill {{
      height: 100%; width: 75%;
      background: linear-gradient(90deg, #00bbf9 0%, #00f5d4 60%, #a3ff12 100%);
      transition: width 80ms linear;
    }}
    #thumb-controls {{
      position: fixed; bottom: 14px; left: 16px; right: 16px; z-index: 22;
      display: flex; justify-content: space-between; align-items: flex-end; pointer-events: none;
    }}
    .thumb-btn {{
      min-width: 116px; height: 62px; padding: 0 18px; border-radius: 16px;
      font-size: 13px; font-weight: 900; letter-spacing: 0.5px;
      cursor: pointer; pointer-events: auto;
      border: 2px solid rgba(255, 255, 255, 0.65);
      box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
    }}
    #btn-jump {{
      background: linear-gradient(180deg, #a3ff12 0%, #55b800 100%);
      color: #061402;
    }}
    #btn-pulse {{
      background: linear-gradient(180deg, #00f5d4 0%, #0077b6 100%);
      color: #031324;
    }}
    #workshop-drawer {{
      display: none; position: fixed; top: 52px; right: 12px; z-index: 30;
      width: 310px; max-width: calc(100vw - 24px);
      background: rgba(7, 16, 44, 0.96);
      border: 1.5px solid #00f5d4; border-radius: 16px; padding: 14px;
    }}
    #workshop-drawer.open {{ display: block; }}
    .pal-row {{ display: flex; gap: 6px; flex-wrap: wrap; margin: 8px 0 12px; }}
    .pal-btn {{
      border: 1.5px solid rgba(255,255,255,0.35); border-radius: 10px;
      padding: 6px 9px; font-size: 11px; font-weight: 800; color: #fff;
      background: rgba(255,255,255,0.07); cursor: pointer;
    }}
  </style>
</head>
<body>
  <div id="esg-root">
    <div id="rotate-overlay" class="show">
      <div>
        <div style="font-size:20px; font-weight:900; color:#00f5d4; margin-bottom:8px;">MODO HORIZONTAL RECOMENDADO</div>
        <div style="font-size:13px; color:#cbd5e1; margin-bottom:14px;">Acuesta el teléfono para jugar VOLT: RUPTURA con ambos pulgares.</div>
        <button class="chip" id="btn-rot-ok">Continuar así</button>
      </div>
    </div>

    <div id="top-hud">
      <div class="hud-group">
        <span class="chip" style="border-color:#a3ff12; color:#a3ff12;">VOLT: RUPTURA · ESG</span>
        <select class="chip" id="sel-sector"></select>
        <button class="chip" id="btn-audio">Audio: ON</button>
        <button class="chip" id="btn-workshop">Taller</button>
        <button class="chip" id="btn-retry">Reiniciar [R]</button>
      </div>
      <div class="hud-group">
        <span class="chip">
          ⚡ <span id="lbl-energy">75%</span>
          <span class="meter-wrap"><span class="meter-fill" id="bar-energy"></span></span>
        </span>
        <span class="chip" id="lbl-mult">x1</span>
        <span class="chip" id="lbl-pct">0%</span>
        <span class="chip" id="lbl-score">PTS 0</span>
        <span class="chip" id="lbl-cores">💠 0</span>
      </div>
    </div>

    <div id="workshop-drawer">
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <strong style="color:#00f5d4; font-size:13px;">TALLER DE NÚCLEO</strong>
        <button class="chip" id="btn-close-ws" style="padding:2px 8px;">✕</button>
      </div>
      <div style="font-size:11px; color:#94a3b8; margin-top:4px;">Paletas de energía:</div>
      <div class="pal-row" id="pal-container"></div>
      <div style="display:flex; gap:6px; flex-wrap:wrap;">
        <button class="pal-btn" id="btn-up-pulse">+ Energía Pulso</button>
        <button class="pal-btn" id="btn-up-shield">+ Salto Aéreo</button>
      </div>
      <div id="ws-msg" style="font-size:11px; color:#a3ff12; margin-top:8px;"></div>
    </div>

    <canvas id="volt-canvas"></canvas>

    <div id="thumb-controls">
      <button class="thumb-btn" id="btn-jump">SALTAR [ESPACIO]</button>
      <button class="thumb-btn" id="btn-pulse">PULSO [SHIFT]</button>
    </div>
  </div>

  <script>
    const SECTORS = {sectors_meta};
    let frame = {initial_state};
    let profile = {profile_json};
    let track = {audio_json};

    const canvas = document.getElementById("volt-canvas");
    const ctx = canvas.getContext("2d");
    const selSector = document.getElementById("sel-sector");
    SECTORS.forEach((sec) => {{
      const opt = document.createElement("option");
      opt.value = String(sec.id);
      opt.textContent = `${{sec.title}} (${{sec.tier}})`;
      selSector.appendChild(opt);
    }});

    let audioCtx = null;
    let audioEnabled = true;
    let noteCursor = 0;
    let jumpHeld = false;
    let lastTs = performance.now();
    let pendingAction = "";

    function ensureAudio() {{
      if (!audioCtx) {{
        const AudioCtor = window.AudioContext || window.webkitAudioContext;
        if (AudioCtor) audioCtx = new AudioCtor();
      }}
      if (audioCtx && audioCtx.state === "suspended") {{
        audioCtx.resume().catch(() => {{}});
      }}
    }}

    function playSynth(freq, dur = 0.09, wave = "triangle", vol = 0.05) {{
      if (!audioEnabled || !audioCtx) return;
      const now = audioCtx.currentTime;
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = wave;
      osc.frequency.setValueAtTime(freq, now);
      gain.gain.setValueAtTime(vol, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + dur);
      osc.connect(gain);
      gain.connect(audioCtx.destination);
      osc.start(now);
      osc.stop(now + dur + 0.01);
    }}

    setInterval(() => {{
      if (!audioEnabled || !audioCtx || audioCtx.state !== "running") return;
      if (!frame || frame.state !== "playing" || (frame.operator && frame.operator.dead)) return;
      const notes = (track && track.notes) || [];
      if (!notes.length) return;
      const n = notes[noteCursor % notes.length];
      noteCursor++;
      playSynth(n.freq, n.duration, n.wave, 0.04);
    }}, 210);

    function resizeCanvas() {{
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.floor(window.innerWidth * dpr);
      canvas.height = Math.floor(window.innerHeight * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      postStep("", 0, window.innerWidth, window.innerHeight);
    }}
    window.addEventListener("resize", resizeCanvas);

    function drawHorizonGrid(w, fy, camX, accent) {{
      ctx.save();
      ctx.strokeStyle = "rgba(0, 245, 212, 0.14)";
      ctx.lineWidth = 1;
      const spacing = 96;
      const offset = -((camX * 0.25) % spacing);
      for (let x = offset; x < w; x += spacing) {{
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, fy);
        ctx.stroke();
      }}
      ctx.strokeStyle = accent || "#00f5d4";
      ctx.lineWidth = 2;
      for (let idx = 0; idx < 4; idx++) {{
        const yLine = fy - 48 - (idx * 68);
        if (yLine > 36) {{
          ctx.globalAlpha = 0.08 + idx * 0.03;
          ctx.beginPath();
          ctx.moveTo(0, yLine);
          ctx.lineTo(w, yLine);
          ctx.stroke();
        }}
      }}
      ctx.restore();
    }}

    function renderGame(f) {{
      const w = window.innerWidth;
      const h = window.innerHeight;
      const fy = f.viewport ? f.viewport.floor_y : h - 108;
      const sec = f.sector || {{}};

      const skyGrad = ctx.createLinearGradient(0, 0, 0, fy);
      skyGrad.addColorStop(0, sec.sky_top || "#050b1e");
      skyGrad.addColorStop(1, sec.sky_bottom || "#0d1b4c");
      ctx.fillStyle = skyGrad;
      ctx.fillRect(0, 0, w, fy);

      drawHorizonGrid(w, fy, f.cam_x || 0, sec.accent || "#00f5d4");

      ctx.fillStyle = "#071129";
      ctx.fillRect(0, fy, w, h - fy);
      ctx.strokeStyle = sec.accent || "#00f5d4";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(0, fy);
      ctx.lineTo(w, fy);
      ctx.stroke();

      const cam = f.cam_x || 0;

      for (const tr of (f.trail || [])) {{
        ctx.save();
        ctx.globalAlpha = tr.alpha * 0.42;
        ctx.fillStyle = tr.color || "#00bbf9";
        ctx.fillRect(tr.x - tr.size * 0.5, tr.y - tr.size * 0.5, tr.size, tr.size);
        ctx.restore();
      }}

      for (const sw of (f.shockwaves || [])) {{
        ctx.save();
        ctx.globalAlpha = sw.alpha;
        ctx.strokeStyle = sw.color || "#00f5d4";
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.arc(sw.x, sw.y, sw.radius, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
      }}

      for (const ent of (f.entities || [])) {{
        const sx = ent.x - cam;
        const sy = ent.y;
        const sz = ent.size;
        if (sx + sz * 2 < -60 || sx - sz * 2 > w + 60) continue;

        if (ent.kind === "platform") {{
          ctx.fillStyle = "rgba(10, 25, 62, 0.94)";
          ctx.strokeStyle = "#00f5d4";
          ctx.lineWidth = 2.5;
          ctx.fillRect(sx, sy, sz, sz);
          ctx.strokeRect(sx, sy, sz, sz);
        }} else if (ent.kind === "barrier_red") {{
          ctx.fillStyle = "rgba(255, 42, 109, 0.28)";
          ctx.strokeStyle = "#ff2a6d";
          ctx.lineWidth = 2.5;
          ctx.fillRect(sx + 4, sy + 2, sz - 8, sz - 4);
          ctx.strokeRect(sx + 4, sy + 2, sz - 8, sz - 4);
        }} else if (ent.kind === "laser_spike") {{
          ctx.fillStyle = ent.disabled ? "#64748b" : "#ff2a6d";
          ctx.beginPath();
          ctx.moveTo(sx + sz * 0.15, sy + sz);
          ctx.lineTo(sx + sz * 0.50, sy + sz * 0.20);
          ctx.lineTo(sx + sz * 0.85, sy + sz);
          ctx.closePath();
          ctx.fill();
        }} else if (ent.kind === "plasma_mine") {{
          ctx.fillStyle = ent.disabled ? "#64748b" : "#ff2a6d";
          ctx.beginPath();
          ctx.arc(sx + sz * 0.5, sy + sz * 0.5, sz * 0.34, 0, Math.PI * 2);
          ctx.fill();
        }} else if (ent.kind === "surge_zone") {{
          const active = Boolean(ent.hazard_active);
          const warn = Number(ent.surge_warning || 0);
          ctx.save();
          ctx.fillStyle = active ? "rgba(255, 42, 109, 0.32)" : `rgba(255, 209, 102, ${{0.06 + warn * 0.16}})`;
          ctx.fillRect(sx + 4, sy - sz * 2.2, sz - 8, sz * 3.2);
          ctx.restore();
        }} else if (ent.kind === "gold_core") {{
          ctx.fillStyle = ent.collected ? "rgba(255, 209, 102, 0.2)" : "#ffd166";
          ctx.beginPath();
          ctx.arc(sx + sz * 0.5, sy + sz * 0.5, sz * 0.30, 0, Math.PI * 2);
          ctx.fill();
        }} else if (ent.kind === "shield_cell") {{
          ctx.strokeStyle = "#00f5d4";
          ctx.lineWidth = 2.5;
          ctx.beginPath();
          ctx.arc(sx + sz * 0.5, sy + sz * 0.5, sz * 0.32, 0, Math.PI * 2);
          ctx.stroke();
        }} else if (ent.kind === "overdrive_cell") {{
          ctx.fillStyle = "#a3ff12";
          ctx.beginPath();
          ctx.arc(sx + sz * 0.5, sy + sz * 0.5, sz * 0.28, 0, Math.PI * 2);
          ctx.fill();
        }} else if (ent.kind === "jump_pad") {{
          ctx.fillStyle = "#00f5d4";
          ctx.fillRect(sx + 6, sy + sz * 0.72, sz - 12, sz * 0.28);
        }}
      }}

      const boss = f.boss;
      if (boss && boss.active && !boss.defeated) {{
        const bx = boss.screen_x;
        const by = boss.y;
        ctx.save();
        ctx.fillStyle = "#1b0b38";
        ctx.strokeStyle = "#ff2a6d";
        ctx.lineWidth = 3;
        ctx.fillRect(bx, by, 84, 84);
        ctx.strokeRect(bx, by, 84, 84);
        ctx.fillStyle = "#ffd166";
        ctx.beginPath();
        ctx.arc(bx + 42, by + 42, 18, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "rgba(255,255,255,0.2)";
        ctx.fillRect(bx, by - 14, 84, 7);
        ctx.fillStyle = "#ff2a6d";
        ctx.fillRect(bx, by - 14, 84 * (boss.hp / Math.max(1, boss.max_hp)), 7);
        for (const pr of (boss.projectiles || [])) {{
          ctx.fillStyle = "#ff2a6d";
          ctx.beginPath();
          ctx.arc(pr.x - cam, pr.y, pr.radius || 11, 0, Math.PI * 2);
          ctx.fill();
        }}
        ctx.restore();
      }}

      const op = f.operator;
      if (op && !op.dead) {{
        ctx.save();
        ctx.translate(op.x + op.size * 0.5, op.y + op.size * 0.5);
        ctx.rotate(op.rotation || 0);
        ctx.fillStyle = op.hull_color || "#a3ff12";
        ctx.strokeStyle = "#050b1e";
        ctx.lineWidth = 2.5;
        ctx.fillRect(-op.size * 0.5, -op.size * 0.5, op.size, op.size);
        ctx.strokeRect(-op.size * 0.5, -op.size * 0.5, op.size, op.size);
        ctx.fillStyle = op.core_color || "#00f5d4";
        ctx.fillRect(-op.size * 0.18, -op.size * 0.18, op.size * 0.36, op.size * 0.36);
        ctx.restore();

        if (op.shield_active) {{
          ctx.save();
          ctx.strokeStyle = "#00f5d4";
          ctx.lineWidth = 2.5;
          ctx.beginPath();
          ctx.arc(op.x + op.size * 0.5, op.y + op.size * 0.5, op.size * 0.75, 0, Math.PI * 2);
          ctx.stroke();
          ctx.restore();
        }}
      }}

      for (const pt of (f.particles || [])) {{
        ctx.save();
        ctx.globalAlpha = pt.alpha;
        ctx.fillStyle = pt.color;
        ctx.fillRect(pt.x - pt.size * 0.5, pt.y - pt.size * 0.5, pt.size, pt.size);
        ctx.restore();
      }}

      const pctE = op ? Math.round((op.energy / Math.max(1, op.max_energy)) * 100) : 0;
      document.getElementById("lbl-energy").textContent = pctE + "%";
      document.getElementById("bar-energy").style.width = pctE + "%";
      document.getElementById("lbl-mult").textContent = "x" + ((op && op.multiplier) || 1);
      document.getElementById("lbl-pct").textContent = (f.progress_pct || 0) + "%";
      document.getElementById("lbl-score").textContent = "PTS " + (f.score || 0);
      document.getElementById("lbl-cores").textContent = "💠 " + (f.cores_bank || 0);
    }}

    function renderWorkshop() {{
      const wrap = document.getElementById("pal-container");
      wrap.innerHTML = "";
      const lo = (profile && profile.loadout) || {{}};
      for (const pal of ((profile && profile.palettes) || [])) {{
        const btn = document.createElement("button");
        btn.className = "pal-btn";
        const active = lo.hull_color === pal.hull;
        btn.style.borderColor = active ? "#a3ff12" : pal.hull;
        btn.textContent = `${{pal.name}}${{pal.cost ? ` (${{pal.cost}}💠)` : ""}}`;
        btn.onclick = async () => {{
          const r = await fetch("/api/volt/workshop", {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify({{ op: "palette", palette_id: pal.id }})
          }});
          const res = await r.json();
          if (res.ok) {{
            profile = res.save;
            document.getElementById("ws-msg").textContent = `Activada: ${{pal.name}}`;
            renderWorkshop();
          }} else {{
            document.getElementById("ws-msg").textContent = "Faltan núcleos para esta paleta.";
          }}
        }};
        wrap.appendChild(btn);
      }}
    }}

    async function postStep(action, dt = 1 / 60, vw = null, vh = null) {{
      const payload = {{ action, dt }};
      if (vw && vh) {{ payload.viewport_w = vw; payload.viewport_h = vh; }}
      try {{
        const r = await fetch("/api/volt/step", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify(payload)
        }});
        if (r.ok) {{
          frame = await r.json();
          renderGame(frame);
        }}
      }} catch (_) {{}}
    }}

    function mainLoop(now) {{
      const dt = Math.min(0.05, (now - lastTs) / 1000);
      lastTs = now;
      const act = pendingAction || (jumpHeld ? "jump" : "");
      pendingAction = "";
      postStep(act, dt);
      requestAnimationFrame(mainLoop);
    }}

    resizeCanvas();
    renderGame(frame);
    renderWorkshop();
    requestAnimationFrame(mainLoop);

    document.getElementById("btn-rot-ok").onclick = () => {{
      ensureAudio();
      document.getElementById("rotate-overlay").classList.remove("show");
    }};
    document.getElementById("btn-audio").onclick = () => {{
      ensureAudio();
      audioEnabled = !audioEnabled;
      document.getElementById("btn-audio").textContent = `Audio: ${{audioEnabled ? "ON" : "OFF"}}`;
    }};
    document.getElementById("btn-workshop").onclick = () => {{
      document.getElementById("workshop-drawer").classList.toggle("open");
    }};
    document.getElementById("btn-close-ws").onclick = () => {{
      document.getElementById("workshop-drawer").classList.remove("open");
    }};
    document.getElementById("btn-up-pulse").onclick = async () => {{
      const r = await fetch("/api/volt/workshop", {{
        method: "POST", headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ op: "upgrade", stat: "pulse" }})
      }});
      const res = await r.json();
      document.getElementById("ws-msg").textContent = res.ok ? `Pulso Nv.${{res.level}}` : "No alcanza o nivel máximo.";
    }};
    document.getElementById("btn-up-shield").onclick = async () => {{
      const r = await fetch("/api/volt/workshop", {{
        method: "POST", headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ op: "upgrade", stat: "shield" }})
      }});
      const res = await r.json();
      document.getElementById("ws-msg").textContent = res.ok ? `Salto Aéreo Nv.${{res.level}}` : "No alcanza o nivel máximo.";
    }};
    document.getElementById("btn-retry").onclick = () => {{ pendingAction = "retry"; }};
    selSector.onchange = () => {{
      ensureAudio();
      postStep("select_sector", 0.016);
      fetch("/api/volt/step", {{
        method: "POST", headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ action: "select_sector", sector_id: Number(selSector.value), dt: 0.016 }})
      }}).then((r) => r.json()).then((d) => {{ frame = d; renderGame(frame); }});
    }};

    const bJump = document.getElementById("btn-jump");
    const bPulse = document.getElementById("btn-pulse");
    bJump.addEventListener("pointerdown", (e) => {{
      e.preventDefault(); ensureAudio(); jumpHeld = true; pendingAction = "jump";
      playSynth(520, 0.08, "square", 0.05);
    }});
    window.addEventListener("pointerup", () => {{ jumpHeld = false; }});
    bPulse.addEventListener("pointerdown", (e) => {{
      e.preventDefault(); ensureAudio(); pendingAction = "pulse";
      playSynth(280, 0.14, "sawtooth", 0.06);
    }});

    window.addEventListener("keydown", (e) => {{
      if (["Space", "ArrowUp", "KeyW"].includes(e.code)) {{
        e.preventDefault(); ensureAudio();
        if (!jumpHeld) pendingAction = "jump";
        jumpHeld = true;
      }} else if (["ShiftLeft", "ShiftRight", "KeyE", "KeyJ", "Enter"].includes(e.code)) {{
        e.preventDefault(); ensureAudio(); pendingAction = "pulse";
      }} else if (e.code === "KeyR") {{
        pendingAction = "retry";
      }} else if (["Digit1", "Digit2", "Digit3", "Digit4"].includes(e.code)) {{
        const sid = Number(e.code.replace("Digit", ""));
        selSector.value = String(sid);
        fetch("/api/volt/step", {{
          method: "POST", headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ action: "select_sector", sector_id: sid, dt: 0.016 }})
        }}).then((r) => r.json()).then((d) => {{ frame = d; renderGame(frame); }});
      }}
    }});
    window.addEventListener("keyup", (e) => {{
      if (["Space", "ArrowUp", "KeyW"].includes(e.code)) {{
        jumpHeld = false;
        pendingAction = "release_jump";
      }}
    }});
  </script>
</body>
</html>
"""
    return Response(html_view, mimetype="text/html; charset=utf-8")


class VoltAccountManager:
    def __init__(self, accounts_path: str = "volt_esg_accounts.json"):
        self.accounts_path = str(accounts_path)
        self.accounts: Dict[str, Dict[str, Any]] = {}
        self.active_email: str = "invitado@volt.esg"
        self.load_accounts()

    @staticmethod
    def normalize_email(raw_email: str) -> str:
        cleaned = str(raw_email or "").strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            return ""
        if len(cleaned) < 5 or len(cleaned) > 120 or " " in cleaned:
            return ""
        return cleaned

    def load_accounts(self) -> None:
        if not self.accounts_path or not os.path.exists(self.accounts_path):
            return
        try:
            with open(self.accounts_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                self.accounts = data
        except Exception:
            pass

    def save_accounts(self) -> None:
        if not self.accounts_path:
            return
        try:
            with open(self.accounts_path, "w", encoding="utf-8") as fh:
                json.dump(self.accounts, fh, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def _default_record(self, email: str, alias: str = "") -> Dict[str, Any]:
        nickname = str(alias or "").strip()[:24]
        if not nickname:
            nickname = email.split("@")[0][:18].upper()
        return {
            "email": email,
            "alias": nickname,
            "best_score": 0,
            "total_cores": 0,
            "unlocked_sectors": [1],
            "cleared_sectors": [],
            "runs_played": 0,
            "loadout": {
                "hull_color": "#a3ff12",
                "core_color": "#00f5d4",
                "trail_color": "#00bbf9",
                "pulse_level": 1,
                "shield_level": 1,
            },
        }

    def login_or_register(self, raw_email: str, alias: str = "") -> Dict[str, Any]:
        email = self.normalize_email(raw_email)
        if not email:
            return {"ok": False, "reason": "invalid_email"}
        is_new = email not in self.accounts
        if is_new:
            self.accounts[email] = self._default_record(email, alias=alias)
        elif alias and str(alias).strip():
            self.accounts[email]["alias"] = str(alias).strip()[:24]
        self.active_email = email
        self.apply_account_to_runtime(email)
        self.save_accounts()
        return {
            "ok": True,
            "is_new": is_new,
            "account": self.accounts[email],
        }

    def apply_account_to_runtime(self, email: str) -> None:
        rec = self.accounts.get(email)
        if not rec:
            return
        ESG_SAVE.data["best_score"] = int(rec.get("best_score", 0))
        ESG_SAVE.data["total_cores"] = int(rec.get("total_cores", 0))
        ESG_SAVE.data["unlocked_sectors"] = list(rec.get("unlocked_sectors", [1]))
        ESG_SAVE.data["cleared_sectors"] = list(rec.get("cleared_sectors", []))
        if isinstance(rec.get("loadout"), dict):
            ESG_SAVE.data["loadout"].update(rec["loadout"])
        VOLT_GAME.best_score = int(rec.get("best_score", 0))
        VOLT_GAME.cores_bank = int(rec.get("total_cores", 0))
        VOLT_GAME.sectors_cleared = list(rec.get("cleared_sectors", []))
        ESG_SAVE.apply_loadout(VOLT_GAME)
        ESG_SAVE.save_to_disk()

    def sync_active_account(self) -> Dict[str, Any]:
        ESG_SAVE.sync_from_core(VOLT_GAME)
        if self.active_email not in self.accounts:
            self.accounts[self.active_email] = self._default_record(self.active_email)
        rec = self.accounts[self.active_email]
        rec["best_score"] = max(int(rec.get("best_score", 0)), int(VOLT_GAME.best_score))
        rec["total_cores"] = int(VOLT_GAME.cores_bank)
        rec["unlocked_sectors"] = list(ESG_SAVE.data.get("unlocked_sectors", [1]))
        rec["cleared_sectors"] = list(ESG_SAVE.data.get("cleared_sectors", []))
        rec["loadout"] = dict(ESG_SAVE.data.get("loadout", {}))
        self.save_accounts()
        return rec

    def current_account(self) -> Dict[str, Any]:
        if self.active_email not in self.accounts:
            self.accounts[self.active_email] = self._default_record(self.active_email, alias="INVITADO")
        return self.accounts[self.active_email]


ESG_ACCOUNTS = VoltAccountManager()
ESG_ACCOUNTS.current_account()


def _wire_account_sync() -> None:
    def _sync_handler(*_args: Any) -> None:
        ESG_ACCOUNTS.sync_active_account()

    VOLT_GAME.subscribe("crash", _sync_handler)
    VOLT_GAME.subscribe("sector_cleared", _sync_handler)
    VOLT_GAME.subscribe("boss_destroyed", _sync_handler)


_wire_account_sync()


VOLT_GAME_GUIDE: Dict[str, Any] = {
    "title": "Cómo jugar VOLT: RUPTURA · Exelsos y Studios Games",
    "orientation": "Juega con el teléfono acostado (modo horizontal) o en computadora a pantalla completa.",
    "controls": [
        {"action": "Saltar / Doble salto", "mobile": "Pulgar izquierdo (SALTAR)", "pc": "Espacio / W / Flecha Arriba"},
        {"action": "Pulso de Sobrecarga", "mobile": "Pulgar derecho (PULSO)", "pc": "Shift / E / J / Enter"},
        {"action": "Reiniciar intento", "mobile": "Botón Reiniciar", "pc": "Tecla R"},
        {"action": "Cambiar sector rápido", "mobile": "Selector superior", "pc": "Teclas 1 a 4"},
    ],
    "rules": [
        "Tu Operador avanza automáticamente en vista lateral 2D; calcula saltos y pulsos al ritmo del sector.",
        "Energía (⚡): se recarga sola y sube con Núcleos Dorados (💠) o al romper barreras rojas con el Pulso.",
        "Pulso de Sobrecarga: destruye barreras rojas, apaga pinchos/minas cercanos por unos segundos y daña al Jefe.",
        "Zonas de Sobrecarga: primero parpadean avisando; luego descargan energía letal.",
        "Cuenta por correo: vincula tu correo electrónico para guardar récord, núcleos, sectores desbloqueados y mejoras del Taller.",
    ],
}


@app.route("/api/volt/guide")
def volt_guide_api() -> Response:
    return jsonify(VOLT_GAME_GUIDE)


@app.route("/api/volt/account", methods=["GET", "POST"])
def volt_account_api() -> Response:
    if request.method == "GET":
        rec = ESG_ACCOUNTS.sync_active_account()
        return jsonify({
            "ok": True,
            "active_email": ESG_ACCOUNTS.active_email,
            "account": rec,
            "total_registered": len(ESG_ACCOUNTS.accounts),
        })

    body = request.get_json(silent=True) or {}
    mode = str(body.get("mode", "login")).strip()
    if mode == "guest":
        res = ESG_ACCOUNTS.login_or_register("invitado@volt.esg", alias="INVITADO")
        return jsonify(res)

    email = str(body.get("email", "")).strip()
    alias = str(body.get("alias", "")).strip()
    res = ESG_ACCOUNTS.login_or_register(email, alias=alias)
    return jsonify(res)


@app.route("/play")
def volt_esg_portal() -> Response:
    sectors_meta = json.dumps([s.meta() for s in VOLT_SECTORS])
    guide_json = json.dumps(VOLT_GAME_GUIDE)
    account_json = json.dumps(ESG_ACCOUNTS.current_account())
    portal_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>VOLT: RUPTURA · Exelsos y Studios Games</title>
  <style>
    * {{ box-sizing: border-box; user-select: none; -webkit-tap-highlight-color: transparent; }}
    html, body {{
      margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden;
      background: #050b1e; color: #ffffff;
      font-family: "Trebuchet MS", "Segoe UI", system-ui, sans-serif;
    }}
    #frame-host {{ position: fixed; inset: 0; width: 100vw; height: 100vh; border: 0; z-index: 1; }}
    #start-portal {{
      position: fixed; inset: 0; z-index: 40;
      background: radial-gradient(circle at 22% 18%, rgba(0, 245, 212, 0.18), transparent 44%),
                  radial-gradient(circle at 82% 80%, rgba(163, 255, 18, 0.15), transparent 46%),
                  linear-gradient(135deg, #04091a 0%, #0b1844 55%, #07112e 100%);
      display: flex; align-items: center; justify-content: center; padding: 14px;
    }}
    #start-portal.hidden {{ display: none; }}
    .portal-grid {{
      width: min(940px, 100%); max-height: 94vh; overflow-y: auto;
      display: grid; grid-template-columns: 1.15fr 1fr; gap: 14px;
      background: rgba(6, 14, 38, 0.92);
      border: 2px solid rgba(0, 245, 212, 0.55);
      border-radius: 20px; padding: 18px;
      box-shadow: 0 22px 60px rgba(0, 0, 0, 0.65);
    }}
    @media (max-width: 720px) {{
      .portal-grid {{ grid-template-columns: 1fr; padding: 14px; }}
    }}
    .card {{
      background: rgba(11, 24, 62, 0.72);
      border: 1px solid rgba(255, 255, 255, 0.14);
      border-radius: 14px; padding: 14px;
    }}
    .studio-tag {{
      display: inline-block; font-size: 10px; font-weight: 900; letter-spacing: 1.2px;
      color: #050b1e; background: #00f5d4; border-radius: 999px; padding: 3px 10px;
    }}
    h1 {{
      margin: 8px 0 4px; font-size: clamp(24px, 4vw, 34px); line-height: 1.05;
      color: #a3ff12; letter-spacing: 0.8px;
    }}
    .sub {{ font-size: 12px; color: #cbd5e1; line-height: 1.45; margin-bottom: 12px; }}
    .field-lbl {{ display: block; font-size: 11px; font-weight: 800; color: #00f5d4; margin: 8px 0 4px; }}
    input.volt-in, select.volt-in {{
      width: 100%; padding: 9px 11px; border-radius: 10px;
      border: 1.5px solid rgba(0, 245, 212, 0.45);
      background: rgba(4, 10, 28, 0.92); color: #ffffff;
      font-size: 13px; font-weight: 700; outline: none;
    }}
    .btn-row {{ display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }}
    .btn-main {{
      flex: 1; min-width: 130px; padding: 11px 14px; border-radius: 12px;
      border: 0; font-size: 13px; font-weight: 900; cursor: pointer;
      background: linear-gradient(90deg, #a3ff12 0%, #00f5d4 100%);
      color: #04101f;
    }}
    .btn-sec {{
      padding: 10px 12px; border-radius: 12px;
      border: 1.5px solid rgba(0, 245, 212, 0.5);
      background: rgba(255, 255, 255, 0.06); color: #ffffff;
      font-size: 12px; font-weight: 800; cursor: pointer;
    }}
    .stat-strip {{
      display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px;
    }}
    .stat-pill {{
      background: rgba(4, 10, 28, 0.85); border: 1px solid rgba(255, 209, 102, 0.4);
      border-radius: 10px; padding: 6px 10px; font-size: 11px; font-weight: 800; color: #ffd166;
    }}
    .guide-list {{ margin: 8px 0 0; padding-left: 16px; font-size: 11.5px; color: #e2e8f0; line-height: 1.45; }}
    .guide-list li {{ margin-bottom: 5px; }}
    #floating-menu-btn {{
      position: fixed; bottom: 84px; left: 16px; z-index: 35;
      background: rgba(6, 14, 38, 0.9); border: 1.5px solid #ffd166;
      color: #ffd166; border-radius: 999px; padding: 6px 12px;
      font-size: 11px; font-weight: 900; cursor: pointer;
    }}
  </style>
</head>
<body>
  <iframe id="frame-host" src="/" title="VOLT: RUPTURA"></iframe>
  <button id="floating-menu-btn">Cuenta / Guía</button>

  <div id="start-portal">
    <div class="portal-grid">
      <div class="card">
        <span class="studio-tag">EXELSOS Y STUDIOS GAMES</span>
        <h1>VOLT: RUPTURA</h1>
        <div class="sub">
          Acción táctica 2D en modo horizontal para teléfono acostado y PC.
          Vincula tu correo electrónico para guardar tu récord, núcleos y mejoras.
        </div>

        <label class="field-lbl" for="in-email">Correo electrónico de jugador</label>
        <input class="volt-in" id="in-email" type="email" placeholder="jugador@correo.com" />

        <label class="field-lbl" for="in-alias">Nombre o etiqueta de Operador (opcional)</label>
        <input class="volt-in" id="in-alias" type="text" maxlength="24" placeholder="OPERADOR-01" />

        <label class="field-lbl" for="in-sector">Sector de despliegue</label>
        <select class="volt-in" id="in-sector"></select>

        <div class="btn-row">
          <button class="btn-main" id="btn-enter-game">ENTRAR Y JUGAR</button>
          <button class="btn-sec" id="btn-guest-game">Modo Invitado</button>
        </div>

        <div class="stat-strip" id="acc-stats"></div>
        <div id="acc-msg" style="font-size:11.5px; color:#00f5d4; margin-top:8px; font-weight:700;"></div>
      </div>

      <div class="card">
        <div style="font-size:13px; font-weight:900; color:#00f5d4;">AJUSTES Y GUÍA DE COMBATE</div>
        <div style="font-size:11px; color:#94a3b8; margin-top:3px;" id="guide-orient"></div>
        <ul class="guide-list" id="guide-controls"></ul>
        <div style="font-size:12px; font-weight:900; color:#a3ff12; margin-top:10px;">Mecánicas del Sector</div>
        <ul class="guide-list" id="guide-rules"></ul>
      </div>
    </div>
  </div>

  <script>
    const PORTAL_SECTORS = {sectors_meta};
    const PORTAL_GUIDE = {guide_json};
    let activeAccount = {account_json};

    const selSec = document.getElementById("in-sector");
    PORTAL_SECTORS.forEach((s) => {{
      const o = document.createElement("option");
      o.value = String(s.id);
      o.textContent = `${{s.title}} · ${{s.tier}} (${{s.bpm}} BPM)`;
      selSec.appendChild(o);
    }});

    document.getElementById("guide-orient").textContent = PORTAL_GUIDE.orientation || "";
    const ulCtrl = document.getElementById("guide-controls");
    (PORTAL_GUIDE.controls || []).forEach((c) => {{
      const li = document.createElement("li");
      li.innerHTML = `<strong>${{c.action}}:</strong> Móvil: ${{c.mobile}} | PC: ${{c.pc}}`;
      ulCtrl.appendChild(li);
    }});
    const ulRules = document.getElementById("guide-rules");
    (PORTAL_GUIDE.rules || []).forEach((r) => {{
      const li = document.createElement("li");
      li.textContent = r;
      ulRules.appendChild(li);
    }});

    function paintAccountStats(acc) {{
      if (!acc) return;
      if (acc.email && acc.email !== "invitado@volt.esg") {{
        document.getElementById("in-email").value = acc.email;
      }}
      if (acc.alias) {{
        document.getElementById("in-alias").value = acc.alias;
      }}
      const box = document.getElementById("acc-stats");
      box.innerHTML = `
        <span class="stat-pill">Operador: ${{acc.alias || "INVITADO"}}</span>
        <span class="stat-pill">Récord: ${{acc.best_score || 0}}</span>
        <span class="stat-pill">Núcleos: 💠 ${{acc.total_cores || 0}}</span>
        <span class="stat-pill">Sectores: ${{(acc.unlocked_sectors || [1]).length}}</span>
      `;
    }}
    paintAccountStats(activeAccount);

    async function launchWithSector(sid) {{
      await fetch("/api/volt/step", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ action: "select_sector", sector_id: Number(sid || 1), dt: 0.016 }})
      }});
      const host = document.getElementById("frame-host");
      host.src = "/?t=" + Date.now();
      document.getElementById("start-portal").classList.add("hidden");
    }}

    document.getElementById("btn-enter-game").onclick = async () => {{
      const email = document.getElementById("in-email").value.trim();
      const alias = document.getElementById("in-alias").value.trim();
      const msg = document.getElementById("acc-msg");
      if (!email) {{
        msg.style.color = "#ff2a6d";
        msg.textContent = "Escribe tu correo electrónico o entra en Modo Invitado.";
        return;
      }}
      const r = await fetch("/api/volt/account", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ mode: "login", email, alias }})
      }});
      const data = await r.json();
      if (!data.ok) {{
        msg.style.color = "#ff2a6d";
        msg.textContent = "Correo no válido. Verifica el formato (ej: usuario@correo.com).";
        return;
      }}
      activeAccount = data.account;
      paintAccountStats(activeAccount);
      msg.style.color = "#a3ff12";
      msg.textContent = data.is_new ? "Cuenta creada y vinculada." : "Progreso cargado.";
      await launchWithSector(selSec.value);
    }};

    document.getElementById("btn-guest-game").onclick = async () => {{
      const r = await fetch("/api/volt/account", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ mode: "guest" }})
      }});
      const data = await r.json();
      if (data.ok) {{
        activeAccount = data.account;
        paintAccountStats(activeAccount);
      }}
      await launchWithSector(selSec.value);
    }};

    document.getElementById("floating-menu-btn").onclick = async () => {{
      const r = await fetch("/api/volt/account");
      const data = await r.json();
      if (data.ok && data.account) {{
        activeAccount = data.account;
        paintAccountStats(activeAccount);
      }}
      document.getElementById("start-portal").classList.remove("hidden");
    }};
  </script>
</body>
</html>
"""
    return Response(portal_html, mimetype="text/html; charset=utf-8")


class VoltStageObjective:
    def __init__(
        self,
        obj_id: str,
        title: str,
        metric: str,
        target: int,
        reward_cores: int,
        reward_score: int,
    ):
        self.obj_id = str(obj_id)
        self.title = str(title)
        self.metric = str(metric)
        self.target = max(1, int(target))
        self.current = 0
        self.reward_cores = max(0, int(reward_cores))
        self.reward_score = max(0, int(reward_score))
        self.completed = False
        self.claimed = False

    def advance(self, delta: int = 1) -> bool:
        if delta <= 0 or self.claimed:
            return False
        self.current = min(self.target, self.current + int(delta))
        if self.current >= self.target:
            self.completed = True
        return self.completed

    def reset_for_new_run(self) -> None:
        if not self.claimed:
            self.current = 0
            self.completed = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.obj_id,
            "title": self.title,
            "metric": self.metric,
            "current": self.current,
            "target": self.target,
            "pct": min(100, int((self.current / float(self.target)) * 100.0)),
            "reward_cores": self.reward_cores,
            "reward_score": self.reward_score,
            "completed": self.completed,
            "claimed": self.claimed,
        }


class VoltFxDirector:
    def __init__(self, core: VoltRupturaCore):
        self.core = core
        self.shake_timer: float = 0.0
        self.shake_intensity: float = 0.0
        self.hitstop_timer: float = 0.0
        self.banner_text: str = "VOLT: RUPTURA · SISTEMA OPERATIVO LISTO"
        self.banner_color: str = "#a3ff12"
        self.banner_ttl: float = 2.8
        self.floating_calls: List[Dict[str, Any]] = []

    def trigger_shake(self, intensity: float = 7.0, duration: float = 0.18) -> None:
        self.shake_intensity = max(self.shake_intensity, float(intensity))
        self.shake_timer = max(self.shake_timer, float(duration))

    def trigger_hitstop(self, duration: float = 0.035) -> None:
        self.hitstop_timer = max(self.hitstop_timer, float(duration))

    def announce(self, text: str, color: str = "#a3ff12", ttl: float = 2.6) -> None:
        self.banner_text = str(text)
        self.banner_color = str(color)
        self.banner_ttl = max(0.6, float(ttl))

    def push_callout(self, x: float, y: float, text: str, color: str = "#ffd166") -> None:
        if len(self.floating_calls) >= 20:
            self.floating_calls.pop(0)
        self.floating_calls.append({
            "x": round(float(x), 1),
            "y": round(float(y), 1),
            "vy": -58.0,
            "text": str(text),
            "color": str(color),
            "ttl": 0.85,
            "max_ttl": 0.85,
        })

    def step(self, dt: float) -> None:
        step_dt = max(0.0, min(VoltConfig.MAX_DT, float(dt)))
        if self.banner_ttl > 0.0:
            self.banner_ttl = max(0.0, self.banner_ttl - step_dt)
        if self.shake_timer > 0.0:
            self.shake_timer = max(0.0, self.shake_timer - step_dt)
            if self.shake_timer == 0.0:
                self.shake_intensity = 0.0
        if self.hitstop_timer > 0.0:
            self.hitstop_timer = max(0.0, self.hitstop_timer - step_dt)

        kept_calls: List[Dict[str, Any]] = []
        for fc in self.floating_calls:
            fc["ttl"] -= step_dt
            if fc["ttl"] > 0.0:
                fc["y"] += fc["vy"] * step_dt
                fc["vy"] *= 0.94
                kept_calls.append(fc)
        self.floating_calls = kept_calls

    def offset_xy(self) -> Tuple[float, float]:
        if self.shake_timer <= 0.0 or self.shake_intensity <= 0.0:
            return (0.0, 0.0)
        dx = random.uniform(-self.shake_intensity, self.shake_intensity)
        dy = random.uniform(-self.shake_intensity, self.shake_intensity)
        return (round(dx, 2), round(dy, 2))

    def state_dict(self) -> Dict[str, Any]:
        ox, oy = self.offset_xy()
        return {
            "shake_x": ox,
            "shake_y": oy,
            "hitstop_active": self.hitstop_timer > 0.0,
            "banner": {
                "active": self.banner_ttl > 0.0,
                "text": self.banner_text if self.banner_ttl > 0.0 else "",
                "color": self.banner_color,
            },
            "callouts": [
                {
                    "x": c["x"],
                    "y": c["y"],
                    "text": c["text"],
                    "color": c["color"],
                    "alpha": round(max(0.0, min(1.0, c["ttl"] / max(0.05, c["max_ttl"]))), 3),
                }
                for c in self.floating_calls
            ],
        }


class VoltRetentionEngine:
    def __init__(self, core: VoltRupturaCore, accounts: VoltAccountManager):
        self.core = core
        self.accounts = accounts
        self.fx = VoltFxDirector(core)
        self.run_history: List[Dict[str, Any]] = []
        self.best_combo: int = 1
        self.total_pulses: int = 0
        self.total_jumps: int = 0
        self.objectives: List[VoltStageObjective] = [
            VoltStageObjective("obj_cores", "Recolectar 10 Núcleos Dorados", "cores", 10, 8, 400),
            VoltStageObjective("obj_pulses", "Disparar 6 Pulsos de Sobrecarga", "pulses", 6, 6, 350),
            VoltStageObjective("obj_mult", "Alcanzar Multiplicador x3", "multiplier", 3, 10, 500),
        ]
        self._bind_events()

    def _bind_events(self) -> None:
        self.core.subscribe("sector_start", self._on_sector_start)
        self.core.subscribe("jump", self._on_jump)
        self.core.subscribe("pulse", self._on_pulse)
        self.core.subscribe("boss_engaged", self._on_boss_engaged)
        self.core.subscribe("boss_destroyed", self._on_boss_destroyed)
        self.core.subscribe("crash", self._on_crash)
        self.core.subscribe("sector_cleared", self._on_sector_cleared)

    def _grant_objective_rewards(self, obj: VoltStageObjective) -> None:
        if obj.claimed:
            return
        obj.completed = True
        obj.claimed = True
        self.core.cores_bank += obj.reward_cores
        self.core.score += obj.reward_score
        if self.core.score > self.core.best_score:
            self.core.best_score = self.core.score
        op = self.core.operator
        self.fx.push_callout(
            op.x + (op.size * 0.5),
            op.y - 16.0,
            f"+{obj.reward_cores}💠  +{obj.reward_score} PTS",
            "#a3ff12",
        )
        self.fx.announce(f"OBJETIVO CUMPLIDO: {obj.title}", "#a3ff12", 2.8)
        self.accounts.sync_active_account()

    def _evaluate_objectives(self) -> None:
        op = self.core.operator
        if op.multiplier > self.best_combo:
            self.best_combo = op.multiplier
        for obj in self.objectives:
            if obj.claimed:
                continue
            if obj.metric == "multiplier":
                obj.current = min(obj.target, max(obj.current, op.multiplier))
                if obj.current >= obj.target:
                    self._grant_objective_rewards(obj)

    def _on_sector_start(self, sector: VoltSectorMap) -> None:
        self.fx.announce(f"{sector.title} · {sector.tier} ({sector.bpm} BPM)", sector.accent, 2.8)
        for obj in self.objectives:
            obj.reset_for_new_run()

    def _on_jump(self, mode: str) -> None:
        self.total_jumps += 1
        op = self.core.operator
        if mode == "air":
            self.core.spawn_sparks(
                op.x + (op.size * 0.5),
                op.y + (op.size * 0.5),
                "#00f5d4",
                count=9,
                speed_lo=65.0,
                speed_hi=220.0,
                ttl=0.26,
            )
            self.fx.push_callout(op.x + 12.0, op.y - 8.0, "DOBLE SALTO", "#00f5d4")

    def _on_pulse(self, hits: int) -> None:
        self.total_pulses += 1
        op = self.core.operator
        cx = op.x + (op.size * 0.5)
        cy = op.y + (op.size * 0.5)
        self.core.spawn_shockwave(cx, cy, VoltConfig.PULSE_RADIUS * 0.72, op.hull_color)
        self.fx.trigger_shake(intensity=5.5 if hits > 0 else 3.0, duration=0.14)
        if hits > 0:
            self.fx.trigger_hitstop(0.025)
            self.fx.push_callout(cx, cy - 22.0, f"PULSO x{hits}", "#00f5d4")
        if hits >= 2:
            self.fx.announce(f"RUPTURA MÚLTIPLE · COMBO x{op.multiplier}", "#ffd166", 1.9)

        for obj in self.objectives:
            if obj.metric == "pulses" and not obj.claimed:
                if obj.advance(1):
                    self._grant_objective_rewards(obj)
        self._evaluate_objectives()

    def _on_boss_engaged(self, boss_name: str) -> None:
        self.fx.trigger_shake(intensity=8.0, duration=0.25)
        self.fx.announce(f"ALERTA DE SECTOR: {boss_name} ACTIVO", "#ff2a6d", 2.8)

    def _on_boss_destroyed(self, boss_name: str) -> None:
        self.core.cores_bank += 6
        self.fx.trigger_shake(intensity=11.0, duration=0.35)
        self.fx.trigger_hitstop(0.045)
        self.fx.push_callout(self.core.boss.offset_x, self.core.boss.y, "+6 NÚCLEOS", "#ffd166")
        self.fx.announce(f"{boss_name} NEUTRALIZADO · +6 NÚCLEOS", "#a3ff12", 3.2)
        self.accounts.sync_active_account()

    def _on_crash(self, final_score: int) -> None:
        sec_id = self.core.sector.sector_id if self.core.sector else 1
        pct = self.core.progress_pct
        self.fx.trigger_shake(intensity=12.0, duration=0.34)
        self.fx.trigger_hitstop(0.04)
        self.run_history.append({
            "ts": int(time.time()),
            "sector_id": sec_id,
            "score": int(final_score),
            "progress_pct": int(pct),
            "multiplier": int(self.core.operator.multiplier),
            "outcome": "crash",
        })
        self.run_history = self.run_history[-30:]
        if pct >= 85:
            self.fx.announce(f"¡A UN PASO ({pct}%)! REINTENTO INMEDIATO", "#ffd166", 3.0)
        elif pct >= 45:
            self.fx.announce(f"CAÍDA EN {pct}% · AJUSTA EL RITMO", "#ff2a6d", 2.5)
        else:
            self.fx.announce(f"RUPTURA EN {pct}% · PULSA REINICIAR [R]", "#ff2a6d", 2.4)
        self.accounts.sync_active_account()

    def _on_sector_cleared(self, sec_id: int) -> None:
        self.core.cores_bank += 10
        self.run_history.append({
            "ts": int(time.time()),
            "sector_id": int(sec_id),
            "score": int(self.core.score),
            "progress_pct": 100,
            "multiplier": int(self.core.operator.multiplier),
            "outcome": "cleared",
        })
        self.run_history = self.run_history[-30:]
        self.fx.announce(f"SECTOR 0{sec_id} ASEGURADO · +10 NÚCLEOS", "#a3ff12", 3.4)
        self.accounts.sync_active_account()

    def tick_retention(self, dt: float) -> None:
        step = max(0.0, min(VoltConfig.MAX_DT, float(dt)))
        self.fx.step(step)
        cur_cores = int(self.core.cores_bank)
        for obj in self.objectives:
            if obj.metric == "cores" and not obj.claimed:
                obj.current = min(obj.target, max(obj.current, cur_cores))
                if obj.current >= obj.target:
                    self._grant_objective_rewards(obj)
        self._evaluate_objectives()

    def snapshot(self) -> Dict[str, Any]:
        acc = self.accounts.current_account()
        return {
            "active_account": {
                "email": acc.get("email", "invitado@volt.esg"),
                "alias": acc.get("alias", "INVITADO"),
                "best_score": acc.get("best_score", 0),
                "total_cores": acc.get("total_cores", 0),
                "unlocked_sectors": acc.get("unlocked_sectors", [1]),
            },
            "stats": {
                "best_combo": self.best_combo,
                "total_pulses": self.total_pulses,
                "total_jumps": self.total_jumps,
                "runs_logged": len(self.run_history),
            },
            "fx": self.fx.state_dict(),
            "objectives": [o.to_dict() for o in self.objectives],
            "recent_runs": list(reversed(self.run_history[-8:])),
        }


ESG_RETENTION = VoltRetentionEngine(VOLT_GAME, ESG_ACCOUNTS)


def _wire_retention_step() -> None:
    orig_update = VOLT_GAME.update

    def _wrapped_update(dt: float) -> None:
        orig_update(dt)
        ESG_RETENTION.tick_retention(dt)

    VOLT_GAME.update = _wrapped_update


_wire_retention_step()


@app.route("/api/volt/retention")
def volt_retention_api() -> Response:
    return jsonify(ESG_RETENTION.snapshot())


@app.route("/hud-pro")
def volt_esg_hud_pro() -> Response:
    pro_html = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>VOLT: RUPTURA · Consola Táctica ESG</title>
  <style>
    * { box-sizing: border-box; user-select: none; -webkit-tap-highlight-color: transparent; }
    html, body {
      margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden;
      background: #050b1e; color: #ffffff;
      font-family: "Trebuchet MS", "Segoe UI", system-ui, sans-serif;
    }
    #game-iframe {
      position: fixed; inset: 0; width: 100vw; height: 100vh; border: 0; z-index: 1;
      transition: transform 60ms linear;
    }
    #fx-callout-layer {
      position: fixed; inset: 0; z-index: 24; pointer-events: none; overflow: hidden;
    }
    .fx-callout {
      position: absolute; transform: translate(-50%, -50%);
      font-size: 12px; font-weight: 900; letter-spacing: 0.5px;
      text-shadow: 0 2px 10px rgba(0, 0, 0, 0.85);
      white-space: nowrap;
    }
    #callsign-banner {
      position: fixed; top: 48px; left: 50%; transform: translateX(-50%); z-index: 28;
      background: rgba(5, 13, 36, 0.93);
      border: 1.5px solid #a3ff12; border-radius: 999px;
      padding: 6px 18px; font-size: 12px; font-weight: 900; letter-spacing: 0.6px;
      color: #a3ff12; box-shadow: 0 10px 28px rgba(0, 0, 0, 0.55);
      pointer-events: none; transition: opacity 150ms ease;
    }
    #callsign-banner.idle { opacity: 0; }
    #pro-bar {
      position: fixed; bottom: 84px; right: 16px; z-index: 28;
      display: flex; align-items: center; gap: 8px; flex-wrap: wrap; max-width: calc(100vw - 32px);
      background: rgba(6, 15, 42, 0.92);
      border: 1.5px solid rgba(0, 245, 212, 0.52);
      border-radius: 14px; padding: 6px 10px; font-size: 11px; font-weight: 800;
    }
    .pro-tag { color: #00f5d4; }
    .pro-mission { color: #ffd166; }
    .pro-btn {
      border: 1px solid rgba(255, 255, 255, 0.35); border-radius: 9px;
      background: rgba(255, 255, 255, 0.08); color: #ffffff;
      padding: 4px 9px; font-size: 11px; font-weight: 800; cursor: pointer;
    }
    #telemetry-modal {
      display: none; position: fixed; top: 54px; left: 12px; z-index: 36;
      width: 340px; max-width: calc(100vw - 24px); max-height: 76vh; overflow-y: auto;
      background: rgba(6, 14, 38, 0.97);
      border: 1.5px solid #00f5d4; border-radius: 16px; padding: 14px;
    }
    #telemetry-modal.open { display: block; }
    .obj-card {
      background: rgba(12, 26, 68, 0.78);
      border: 1px solid rgba(255, 255, 255, 0.14);
      border-radius: 10px; padding: 8px 10px; margin-bottom: 8px;
    }
    .obj-top { display: flex; justify-content: space-between; font-size: 11px; font-weight: 800; }
    .obj-bar {
      width: 100%; height: 6px; border-radius: 999px;
      background: rgba(255, 255, 255, 0.12); overflow: hidden; margin-top: 5px;
    }
    .obj-fill {
      height: 100%; width: 0%;
      background: linear-gradient(90deg, #00f5d4 0%, #a3ff12 100%);
    }
    .run-row {
      display: flex; justify-content: space-between; font-size: 11px;
      padding: 5px 0; border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    }
  </style>
</head>
<body>
  <iframe id="game-iframe" src="/play" title="VOLT: RUPTURA"></iframe>
  <div id="fx-callout-layer"></div>
  <div id="callsign-banner" class="idle"></div>

  <div id="pro-bar">
    <span class="pro-tag" id="lbl-pilot">PILOTO: INVITADO</span>
    <span class="pro-mission" id="lbl-mission">Objetivos: 0/3</span>
    <button class="pro-btn" id="btn-telemetry">Misiones y Logs</button>
    <button class="pro-btn" id="btn-quick-retry">Reintentar</button>
  </div>

  <div id="telemetry-modal">
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
      <strong style="color:#00f5d4; font-size:12px;">OBJETIVOS DE SECTOR · ESG</strong>
      <button class="pro-btn" id="btn-close-tel">✕</button>
    </div>
    <div id="objectives-box"></div>
    <div id="stats-box" style="font-size:11px; color:#94a3b8; margin:8px 0;"></div>
    <div style="color:#ffd166; font-size:11px; font-weight:900; margin-bottom:4px;">HISTORIAL RECIENTE</div>
    <div id="runs-list"></div>
  </div>

  <script>
    const iframeEl = document.getElementById("game-iframe");
    const calloutLayer = document.getElementById("fx-callout-layer");
    const bannerEl = document.getElementById("callsign-banner");
    const pilotEl = document.getElementById("lbl-pilot");
    const missionEl = document.getElementById("lbl-mission");
    const objBoxEl = document.getElementById("objectives-box");
    const statsBoxEl = document.getElementById("stats-box");
    const runsListEl = document.getElementById("runs-list");

    function renderCallouts(list) {
      calloutLayer.innerHTML = "";
      for (const c of (list || [])) {
        const el = document.createElement("div");
        el.className = "fx-callout";
        el.style.left = `${c.x}px`;
        el.style.top = `${c.y}px`;
        el.style.color = c.color || "#ffd166";
        el.style.opacity = String(c.alpha != null ? c.alpha : 1);
        el.textContent = c.text || "";
        calloutLayer.appendChild(el);
      }
    }

    async function pollRetention() {
      try {
        const r = await fetch("/api/volt/retention");
        if (!r.ok) return;
        const snap = await r.json();

        const acc = snap.active_account || {};
        pilotEl.textContent = `PILOTO: ${acc.alias || "INVITADO"} · RÉCORD ${acc.best_score || 0}`;

        const objs = snap.objectives || [];
        const doneCount = objs.filter((o) => o.claimed).length;
        missionEl.textContent = `Objetivos: ${doneCount}/${objs.length}`;

        const fx = snap.fx || {};
        const sx = Number(fx.shake_x || 0);
        const sy = Number(fx.shake_y || 0);
        iframeEl.style.transform = (sx || sy) ? `translate(${sx}px, ${sy}px)` : "";
        renderCallouts(fx.callouts || []);

        const b = fx.banner || {};
        if (b.active && b.text) {
          bannerEl.textContent = b.text;
          bannerEl.style.color = b.color || "#a3ff12";
          bannerEl.style.borderColor = b.color || "#a3ff12";
          bannerEl.classList.remove("idle");
        } else {
          bannerEl.classList.add("idle");
        }

        objBoxEl.innerHTML = objs.map((o) => `
          <div class="obj-card">
            <div class="obj-top">
              <span>${o.title}</span>
              <span style="color:${o.claimed ? "#a3ff12" : "#ffd166"};">${o.current}/${o.target} (+${o.reward_cores}💠)</span>
            </div>
            <div class="obj-bar"><div class="obj-fill" style="width:${o.pct || 0}%;"></div></div>
          </div>
        `).join("");

        const st = snap.stats || {};
        statsBoxEl.textContent = `Mejor Combo: x${st.best_combo || 1} · Pulsos: ${st.total_pulses || 0} · Saltos: ${st.total_jumps || 0}`;

        const runs = snap.recent_runs || [];
        if (!runs.length) {
          runsListEl.innerHTML = `<div style="font-size:11px; color:#94a3b8;">Aún no hay partidas cerradas.</div>`;
        } else {
          runsListEl.innerHTML = runs.map((item) => `
            <div class="run-row">
              <span>Sec 0${item.sector_id} · ${item.progress_pct}% (x${item.multiplier || 1})</span>
              <strong style="color:${item.outcome === "cleared" ? "#a3ff12" : "#ffd166"};">PTS ${item.score}</strong>
            </div>
          `).join("");
        }
      } catch (_) {}
    }

    document.getElementById("btn-telemetry").onclick = () => {
      document.getElementById("telemetry-modal").classList.toggle("open");
    };
    document.getElementById("btn-close-tel").onclick = () => {
      document.getElementById("telemetry-modal").classList.remove("open");
    };
    document.getElementById("btn-quick-retry").onclick = async () => {
      await fetch("/api/volt/step", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "retry", dt: 0.016 })
      });
    };

    pollRetention();
    setInterval(pollRetention, 260);
  </script>
</body>
</html>
"""
    return Response(pro_html, mimetype="text/html; charset=utf-8")


import threading
import traceback


class VoltErrorLogBook:
    def __init__(self, max_entries: int = 160, log_file_path: str = "volt_esg_runtime.log"):
        self.max_entries = max(30, int(max_entries))
        self.log_file_path = str(log_file_path)
        self.entries: List[Dict[str, Any]] = []
        self._lock = threading.Lock()

    def record(self, level: str, source: str, message: str, detail: str = "") -> Dict[str, Any]:
        entry = {
            "ts": int(time.time()),
            "level": str(level or "INFO").upper(),
            "source": str(source or "volt_core"),
            "message": str(message or ""),
            "detail": str(detail or "")[:450],
        }
        with self._lock:
            self.entries.append(entry)
            if len(self.entries) > self.max_entries:
                self.entries = self.entries[-self.max_entries:]
            if self.log_file_path:
                try:
                    with open(self.log_file_path, "a", encoding="utf-8") as fh:
                        fh.write(
                            f"[{entry['ts']}] [{entry['level']}] [{entry['source']}] "
                            f"{entry['message']} {entry['detail']}\n"
                        )
                except Exception:
                    pass
        return entry

    def capture_exception(self, source: str, exc: BaseException) -> Dict[str, Any]:
        tb_text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-420:]
        return self.record("ERROR", source, f"{type(exc).__name__}: {exc}", tb_text)

    def recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            return list(reversed(self.entries[-max(1, int(limit)):]))


class VoltSectorIntelEngine:
    def __init__(self, core: VoltRupturaCore, accounts: VoltAccountManager, retention: VoltRetentionEngine):
        self.core = core
        self.accounts = accounts
        self.retention = retention
        self.sector_records: Dict[int, Dict[str, Any]] = {}
        self._init_sector_records()
        self._bind_intel_events()

    def _init_sector_records(self) -> None:
        for sec in VOLT_SECTORS:
            sid = int(sec.sector_id)
            self.sector_records[sid] = {
                "sector_id": sid,
                "title": sec.title,
                "tier": sec.tier,
                "bpm": sec.bpm,
                "attempts": 0,
                "best_score": 0,
                "best_pct": 0,
                "clears": 0,
                "bosses_downed": 0,
                "last_outcome": "unplayed",
                "last_updated": 0,
            }

    def _active_sector_id(self) -> int:
        if self.core.sector is not None:
            return int(self.core.sector.sector_id)
        return 1

    def _bind_intel_events(self) -> None:
        self.core.subscribe("sector_start", self._on_sector_start)
        self.core.subscribe("boss_destroyed", self._on_boss_destroyed)
        self.core.subscribe("crash", self._on_crash)
        self.core.subscribe("sector_cleared", self._on_sector_cleared)

    def _on_sector_start(self, sector: VoltSectorMap) -> None:
        sid = int(sector.sector_id)
        if sid not in self.sector_records:
            self._init_sector_records()
        rec = self.sector_records[sid]
        rec["attempts"] = int(rec.get("attempts", 0)) + 1
        rec["last_updated"] = int(time.time())

    def _on_boss_destroyed(self, _boss_name: str) -> None:
        sid = self._active_sector_id()
        rec = self.sector_records.get(sid)
        if rec:
            rec["bosses_downed"] = int(rec.get("bosses_downed", 0)) + 1
            rec["last_updated"] = int(time.time())

    def _on_crash(self, final_score: int) -> None:
        sid = self._active_sector_id()
        rec = self.sector_records.get(sid)
        if rec:
            rec["best_score"] = max(int(rec.get("best_score", 0)), int(final_score))
            rec["best_pct"] = max(int(rec.get("best_pct", 0)), int(self.core.progress_pct))
            rec["last_outcome"] = "crash"
            rec["last_updated"] = int(time.time())

    def _on_sector_cleared(self, sec_id: int) -> None:
        sid = int(sec_id)
        rec = self.sector_records.get(sid)
        if rec:
            rec["best_score"] = max(int(rec.get("best_score", 0)), int(self.core.score))
            rec["best_pct"] = 100
            rec["clears"] = int(rec.get("clears", 0)) + 1
            rec["last_outcome"] = "cleared"
            rec["last_updated"] = int(time.time())

    def build_matrix(self) -> List[Dict[str, Any]]:
        unlocked = set(int(x) for x in ESG_SAVE.data.get("unlocked_sectors", [1]))
        cleared = set(int(x) for x in ESG_SAVE.data.get("cleared_sectors", []))
        rows: List[Dict[str, Any]] = []
        for sec in VOLT_SECTORS:
            sid = int(sec.sector_id)
            rec = self.sector_records.get(sid, {})
            is_unlocked = (sid == 1) or (sid in unlocked) or ((sid - 1) in cleared)
            rows.append({
                "sector_id": sid,
                "title": sec.title,
                "tier": sec.tier,
                "bpm": sec.bpm,
                "base_speed": round(sec.base_speed, 1),
                "accent": sec.accent,
                "unlocked": is_unlocked,
                "cleared": sid in cleared,
                "attempts": int(rec.get("attempts", 0)),
                "best_score": int(rec.get("best_score", 0)),
                "best_pct": int(rec.get("best_pct", 0)),
                "clears": int(rec.get("clears", 0)),
                "bosses_downed": int(rec.get("bosses_downed", 0)),
                "last_outcome": str(rec.get("last_outcome", "unplayed")),
            })
        return rows

    def build_leaderboard_snapshot(self) -> Dict[str, Any]:
        acc = self.accounts.current_account()
        active_email = str(acc.get("email", "invitado@volt.esg"))
        active_alias = str(acc.get("alias", "INVITADO"))
        active_best = max(int(acc.get("best_score", 0)), int(self.core.best_score))
        active_cores = max(int(acc.get("total_cores", 0)), int(self.core.cores_bank))
        active_clears = len(acc.get("cleared_sectors", self.core.sectors_cleared))

        entries: List[Dict[str, Any]] = [
            {
                "alias": active_alias,
                "email_masked": self._mask_email(active_email),
                "best_score": active_best,
                "total_cores": active_cores,
                "cleared_count": active_clears,
                "is_current": True,
            },
            {
                "alias": "NEXUS-ALPHA",
                "email_masked": "n***@volt.esg",
                "best_score": 4850,
                "total_cores": 64,
                "cleared_count": 3,
                "is_current": False,
            },
            {
                "alias": "KINETIC-09",
                "email_masked": "k***@volt.esg",
                "best_score": 3420,
                "total_cores": 42,
                "cleared_count": 2,
                "is_current": False,
            },
            {
                "alias": "ARC-DRIFTER",
                "email_masked": "a***@volt.esg",
                "best_score": 2190,
                "total_cores": 28,
                "cleared_count": 1,
                "is_current": False,
            },
        ]
        entries.sort(key=lambda item: (-int(item["best_score"]), -int(item["total_cores"])))
        for idx, item in enumerate(entries):
            item["rank"] = idx + 1

        return {
            "entries": entries,
            "sector_matrix": self.build_matrix(),
            "stats": {
                "best_combo": self.retention.best_combo,
                "total_pulses": self.retention.total_pulses,
                "total_jumps": self.retention.total_jumps,
                "runs_logged": len(self.retention.run_history),
            },
        }

    @staticmethod
    def _mask_email(email: str) -> str:
        clean = str(email or "").strip().lower()
        if "@" not in clean:
            return "invitado@volt.esg"
        local, domain = clean.split("@", 1)
        prefix = local[:1] if local else "u"
        return f"{prefix}***@{domain}"


class VoltDiagnosticsMonitor:
    def __init__(
        self,
        core: VoltRupturaCore,
        accounts: VoltAccountManager,
        retention: VoltRetentionEngine,
        intel: VoltSectorIntelEngine,
    ):
        self.core = core
        self.accounts = accounts
        self.retention = retention
        self.intel = intel
        self.logs = VoltErrorLogBook()
        self.started_at = int(time.time())
        self.step_calls = 0
        self.error_count = 0
        self.last_dt = 0.016
        self.last_action = "none"

    def mark_step(self, dt: float, action: str = "") -> None:
        self.step_calls += 1
        self.last_dt = round(max(0.0, float(dt)), 5)
        if action:
            self.last_action = str(action)[:40]

    def mark_error(self, source: str, exc: BaseException) -> None:
        self.error_count += 1
        self.logs.capture_exception(source, exc)

    def _check_file(self, path: str) -> Dict[str, Any]:
        exists = bool(path and os.path.exists(path))
        size_bytes = os.path.getsize(path) if exists else 0
        return {"path": path, "exists": exists, "size_bytes": size_bytes}

    def run_self_check(self) -> Dict[str, Any]:
        fy = self.core.floor_y()
        op_box = self.core.operator.hitbox(self.core.cam_x)
        sector_count = len(VOLT_SECTORS)
        active_sid = self.core.sector.sector_id if self.core.sector else None
        checks = [
            {
                "name": "floor_geometry",
                "ok": fy > VoltConfig.CEILING_MIN_Y and self.core.height > fy,
                "detail": f"floor_y={round(fy, 1)} height={self.core.height}",
            },
            {
                "name": "operator_hitbox",
                "ok": op_box.w > 0 and op_box.h > 0,
                "detail": f"w={round(op_box.w, 1)} h={round(op_box.h, 1)}",
            },
            {
                "name": "sectors_loaded",
                "ok": sector_count >= 1 and active_sid is not None,
                "detail": f"total={sector_count} active={active_sid}",
            },
            {
                "name": "account_store",
                "ok": bool(self.accounts.active_email),
                "detail": f"active={self.accounts.active_email} total={len(self.accounts.accounts)}",
            },
            {
                "name": "retention_engine",
                "ok": len(self.retention.objectives) >= 1,
                "detail": f"objectives={len(self.retention.objectives)} runs={len(self.retention.run_history)}",
            },
            {
                "name": "sector_intel_matrix",
                "ok": len(self.intel.build_matrix()) == sector_count,
                "detail": f"matrix_rows={len(self.intel.build_matrix())}",
            },
        ]
        all_ok = all(item["ok"] for item in checks)
        return {
            "ok": all_ok,
            "service": "VOLT: RUPTURA · Exelsos y Studios Games",
            "uptime_sec": max(0, int(time.time()) - self.started_at),
            "step_calls": self.step_calls,
            "error_count": self.error_count,
            "last_dt": self.last_dt,
            "last_action": self.last_action,
            "checks": checks,
            "storage": {
                "save": self._check_file(ESG_SAVE.save_path),
                "accounts": self._check_file(self.accounts.accounts_path),
                "runtime_log": self._check_file(self.logs.log_file_path),
            },
            "routes": [
                "/",
                "/play",
                "/hud-pro",
                "/release",
                "/health",
                "/api/volt/state",
                "/api/volt/step",
                "/api/volt/sectors",
                "/api/volt/profile",
                "/api/volt/workshop",
                "/api/volt/guide",
                "/api/volt/account",
                "/api/volt/retention",
                "/api/volt/intel",
                "/api/volt/diagnostics",
                "/api/volt/deploy-manifest",
            ],
        }


ESG_INTEL = VoltSectorIntelEngine(VOLT_GAME, ESG_ACCOUNTS, ESG_RETENTION)
ESG_DIAGNOSTICS = VoltDiagnosticsMonitor(VOLT_GAME, ESG_ACCOUNTS, ESG_RETENTION, ESG_INTEL)
ESG_DIAGNOSTICS.logs.record(
    "INFO",
    "boot_part5",
    "Módulo completo de telemetría, clasificación, diagnóstico y despliegue inicializado.",
)


def _wire_diagnostics_hooks() -> None:
    orig_update = VOLT_GAME.update

    def _tracked_update(dt: float) -> None:
        ESG_DIAGNOSTICS.mark_step(dt, VOLT_GAME.last_event)
        orig_update(dt)

    VOLT_GAME.update = _tracked_update

    @app.errorhandler(Exception)
    def _handle_volt_exception(err: Exception) -> Response:
        ESG_DIAGNOSTICS.mark_error("flask_router", err)
        code = getattr(err, "code", 500)
        if not isinstance(code, int) or code < 400 or code > 599:
            code = 500
        return jsonify({
            "ok": False,
            "error": type(err).__name__,
            "message": str(err),
            "diagnostics_endpoint": "/api/volt/diagnostics",
        }), code


_wire_diagnostics_hooks()


@app.route("/api/volt/intel")
def volt_intel_api() -> Response:
    try:
        return jsonify({
            "ok": True,
            "intel": ESG_INTEL.build_leaderboard_snapshot(),
        })
    except Exception as exc:
        ESG_DIAGNOSTICS.mark_error("intel_api", exc)
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/api/volt/diagnostics")
def volt_diagnostics_api() -> Response:
    try:
        report = ESG_DIAGNOSTICS.run_self_check()
        report["recent_logs"] = ESG_DIAGNOSTICS.logs.recent(40)
        return jsonify(report)
    except Exception as exc:
        ESG_DIAGNOSTICS.mark_error("diagnostics_api", exc)
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/api/volt/deploy-manifest")
def volt_deploy_manifest_api() -> Response:
    manifest = {
        "brand": "Exelsos y Studios Games",
        "project": "VOLT: RUPTURA",
        "repo_slug": "volt-esg",
        "entry_file": "volt-esg.py",
        "recommended_start_command": "gunicorn volt-esg:app --bind 0.0.0.0:$PORT",
        "local_run_command": "python volt-esg.py",
        "requirements_suggested": ["flask>=3.0.0", "gunicorn>=22.0.0"],
        "render_checklist": [
            "Sube volt-esg.py y requirements.txt (con flask y gunicorn) al repositorio volt-esg en GitHub.",
            "Crea un Web Service en Render conectado a volt-esg.",
            "Configura Build Command: pip install -r requirements.txt",
            "Configura Start Command: gunicorn volt-esg:app --bind 0.0.0.0:$PORT",
            "Abre /release o /hud-pro y revisa /api/volt/diagnostics para confirmar estado OK.",
        ],
        "extension_hooks": {
            "commercial_future_zone": "Encima del bloque if __name__ == '__main__': (monedas de electricidad, diamantes, tienda, pases y editor).",
        },
    }
    return jsonify(manifest)


@app.route("/release")
def volt_esg_release_console() -> Response:
    release_html = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>VOLT: RUPTURA · Consola de Cierre y Despliegue ESG</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 14px; min-height: 100vh;
      background: radial-gradient(circle at 18% 12%, rgba(0, 245, 212, 0.14), transparent 45%),
                  radial-gradient(circle at 85% 82%, rgba(163, 255, 18, 0.10), transparent 48%),
                  linear-gradient(145deg, #040919 0%, #0a163d 55%, #061029 100%);
      color: #f8fafc; font-family: "Trebuchet MS", "Segoe UI", system-ui, sans-serif;
    }
    .wrap { max-width: 1120px; margin: 0 auto; }
    .top-bar {
      display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
      background: rgba(8, 18, 48, 0.92); border: 1.5px solid rgba(0, 245, 212, 0.55);
      border-radius: 16px; padding: 12px 16px; margin-bottom: 14px;
    }
    .badge {
      display: inline-block; padding: 3px 10px; border-radius: 999px;
      background: #a3ff12; color: #050d1c; font-size: 10px; font-weight: 900; letter-spacing: 0.9px;
    }
    h1 { margin: 4px 0 0; font-size: 22px; color: #00f5d4; }
    .actions { display: flex; gap: 8px; flex-wrap: wrap; }
    .btn {
      padding: 8px 13px; border-radius: 10px; border: 1.5px solid rgba(0, 245, 212, 0.55);
      background: rgba(255, 255, 255, 0.08); color: #ffffff;
      font-size: 12px; font-weight: 800; cursor: pointer; text-decoration: none;
    }
    .btn-go {
      background: linear-gradient(90deg, #a3ff12 0%, #00f5d4 100%);
      color: #051120; border: 0;
    }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; }
    .panel {
      background: rgba(8, 18, 48, 0.90);
      border: 1px solid rgba(255, 255, 255, 0.14);
      border-radius: 16px; padding: 14px;
    }
    .panel h2 { margin: 0 0 10px; font-size: 14px; color: #ffd166; }
    .chk-row {
      display: flex; justify-content: space-between; align-items: center; gap: 8px;
      padding: 6px 8px; border-radius: 9px; background: rgba(4, 10, 28, 0.72);
      margin-bottom: 6px; font-size: 12px;
    }
    .ok-pill { color: #a3ff12; font-weight: 900; }
    .fail-pill { color: #ff2a6d; font-weight: 900; }
    .cmd-box {
      background: #030714; border: 1px solid rgba(0, 245, 212, 0.35);
      border-radius: 10px; padding: 9px 11px; font-family: monospace; font-size: 12px;
      color: #00f5d4; margin-bottom: 8px; overflow-x: auto;
    }
    .step-ol { margin: 0; padding-left: 18px; font-size: 12px; line-height: 1.55; color: #e2e8f0; }
    .step-ol li { margin-bottom: 6px; }
    .board-row {
      display: flex; justify-content: space-between; align-items: center; gap: 8px;
      padding: 6px 8px; border-radius: 9px; background: rgba(4, 10, 28, 0.72);
      margin-bottom: 6px; font-size: 12px;
    }
    .sec-row {
      display: flex; justify-content: space-between; align-items: center; gap: 8px;
      padding: 6px 8px; border-radius: 9px; background: rgba(12, 24, 62, 0.65);
      margin-bottom: 6px; font-size: 11.5px;
    }
    .log-list {
      max-height: 220px; overflow-y: auto; font-family: monospace; font-size: 11px;
      background: #030714; border-radius: 10px; padding: 8px; border: 1px solid rgba(255,255,255,0.1);
    }
    .log-item { padding: 3px 0; border-bottom: 1px solid rgba(255,255,255,0.06); color: #cbd5e1; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top-bar">
      <div>
        <span class="badge">EXELSOS Y STUDIOS GAMES · VOLT-ESG</span>
        <h1>VOLT: RUPTURA · Verificación y Despliegue</h1>
      </div>
      <div class="actions">
        <a class="btn btn-go" href="/hud-pro">Abrir Juego (/hud-pro)</a>
        <a class="btn" href="/play">Portada (/play)</a>
        <button class="btn" id="btn-refresh">Actualizar Diagnóstico</button>
      </div>
    </div>

    <div class="grid">
      <div class="panel">
        <h2>Autodiagnóstico del Sistema</h2>
        <div id="health-summary" style="font-size:12px; color:#00f5d4; margin-bottom:8px;"></div>
        <div id="checks-box"></div>
        <div id="storage-box" style="font-size:11px; color:#94a3b8; margin-top:8px;"></div>
      </div>

      <div class="panel">
        <h2>Guía Rápida · GitHub y Render</h2>
        <div class="cmd-box" id="cmd-local">python volt-esg.py</div>
        <div class="cmd-box" id="cmd-render">gunicorn volt-esg:app --bind 0.0.0.0:$PORT</div>
        <ol class="step-ol" id="checklist-box"></ol>
      </div>

      <div class="panel">
        <h2>Clasificación de Operadores</h2>
        <div id="leaderboard-box"></div>
      </div>

      <div class="panel">
        <h2>Matriz de Sectores</h2>
        <div id="sector-matrix-box"></div>
      </div>

      <div class="panel" style="grid-column: 1 / -1;">
        <h2>Bitácora de Eventos y Errores</h2>
        <div class="log-list" id="logs-box"></div>
      </div>
    </div>
  </div>

  <script>
    async function refreshReleaseConsole() {
      try {
        const [rDiag, rMan, rIntel] = await Promise.all([
          fetch("/api/volt/diagnostics"),
          fetch("/api/volt/deploy-manifest"),
          fetch("/api/volt/intel")
        ]);
        if (rMan.ok) {
          const man = await rMan.json();
          document.getElementById("cmd-local").textContent = man.local_run_command || "python volt-esg.py";
          document.getElementById("cmd-render").textContent = man.recommended_start_command || "gunicorn volt-esg:app --bind 0.0.0.0:$PORT";
          const listEl = document.getElementById("checklist-box");
          listEl.innerHTML = (man.render_checklist || []).map((s) => `<li>${s}</li>`).join("");
        }
        if (rDiag.ok) {
          const d = await rDiag.json();
          document.getElementById("health-summary").textContent =
            `Estado: ${d.ok ? "OPERATIVO" : "REVISAR"} · Uptime: ${d.uptime_sec}s · Pasos: ${d.step_calls} · Errores: ${d.error_count} · Última acción: ${d.last_action || "none"}`;

          const cBox = document.getElementById("checks-box");
          cBox.innerHTML = (d.checks || []).map((c) => `
            <div class="chk-row">
              <span><strong>${c.name}</strong> · <span style="color:#94a3b8;">${c.detail}</span></span>
              <span class="${c.ok ? "ok-pill" : "fail-pill"}">${c.ok ? "OK" : "FALLO"}</span>
            </div>
          `).join("");

          const st = d.storage || {};
          const sKeys = Object.keys(st);
          document.getElementById("storage-box").textContent = "Persistencia: " + sKeys.map((k) => {
            const item = st[k] || {};
            return `${k}(${item.exists ? item.size_bytes + "B" : "memoria"})`;
          }).join(" · ");

          const lBox = document.getElementById("logs-box");
          const logs = d.recent_logs || [];
          lBox.innerHTML = logs.length
            ? logs.map((l) => `<div class="log-item">[${l.level}] (${l.source}) ${l.message}</div>`).join("")
            : `<div class="log-item">Sin registros aún.</div>`;
        }
        if (rIntel.ok) {
          const intelData = await rIntel.json();
          const snap = intelData.intel || {};
          const entries = snap.entries || [];
          document.getElementById("leaderboard-box").innerHTML = entries.map((e) => `
            <div class="board-row">
              <span>
                <strong style="color:${e.is_current ? "#a3ff12" : "#00f5d4"};">#${e.rank} ${e.alias}</strong>
                <span style="color:#94a3b8;">(${e.email_masked})</span>
              </span>
              <span>
                <strong style="color:#ffd166;">PTS ${e.best_score}</strong> · 💠 ${e.total_cores}
              </span>
            </div>
          `).join("");

          const matrix = snap.sector_matrix || [];
          document.getElementById("sector-matrix-box").innerHTML = matrix.map((m) => `
            <div class="sec-row">
              <span>
                <strong>${m.title}</strong> · <span style="color:#94a3b8;">${m.tier} (${m.bpm} BPM)</span>
              </span>
              <span>
                <span style="color:${m.cleared ? "#a3ff12" : (m.unlocked ? "#00f5d4" : "#ff2a6d")}; font-weight:800;">
                  ${m.cleared ? "SUPERADO" : (m.unlocked ? "ACTIVO" : "BLOQUEADO")}
                </span>
                · Mejor: ${m.best_pct}% (${m.best_score} pts)
              </span>
            </div>
          `).join("");
        }
      } catch (err) {
        document.getElementById("health-summary").textContent = "Error consultando diagnóstico: " + err;
      }
    }

    document.getElementById("btn-refresh").onclick = refreshReleaseConsole;
    refreshReleaseConsole();
  </script>
</body>
</html>
"""
    return Response(release_html, mimetype="text/html; charset=utf-8")


if __name__ == "__main__":
    host_addr = os.environ.get("HOST", "0.0.0.0")
    port_num = int(os.environ.get("PORT", "5000"))
    debug_flag = os.environ.get("FLASK_DEBUG", "0").strip() in ("1", "true", "True", "yes", "YES")
    ESG_DIAGNOSTICS.logs.record("INFO", "server_start", f"Iniciando VOLT: RUPTURA en {host_addr}:{port_num}")
    app.run(host=host_addr, port=port_num, debug=debug_flag)
# VOLT: RUPTURA · Exelsos y Studios Games (volt-esg) — Cierre listo para escalar y desplegar con broche de oro.
