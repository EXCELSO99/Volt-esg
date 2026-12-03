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
