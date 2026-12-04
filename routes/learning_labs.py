import math
from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request

from db.connection import get_db


learning_labs_bp = Blueprint("learning_labs", __name__)

PHYSICS = {
    "motion": {
        "title": "Motion with constant acceleration",
        "description": "Explore one-dimensional motion using constant acceleration equations.",
        "formula": "v = u + at; s = ut + ½at²",
        "fields": [
            {"id": "initial_velocity", "label": "Initial velocity (m/s)", "min": -100, "max": 100, "step": 0.1, "default": 0},
            {"id": "acceleration", "label": "Acceleration (m/s²)", "min": -30, "max": 30, "step": 0.1, "default": 2},
            {"id": "time", "label": "Time (s)", "min": 0, "max": 60, "step": 0.1, "default": 5},
        ],
    },
    "force": {
        "title": "Newton’s second law",
        "description": "Change mass and net force to explore the resulting acceleration.",
        "formula": "a = Fnet ÷ m",
        "fields": [
            {"id": "mass", "label": "Mass (kg)", "min": 0.1, "max": 1000, "step": 0.1, "default": 2},
            {"id": "net_force", "label": "Net force (N)", "min": -10000, "max": 10000, "step": 0.1, "default": 10},
        ],
    },
    "ohms-law": {
        "title": "Ohm’s law (conceptual low-voltage model)",
        "description": "Explore the relationship between voltage, resistance, and current in an ideal resistor model.",
        "formula": "I = V ÷ R",
        "fields": [
            {"id": "voltage", "label": "Voltage (V, maximum 12)", "min": 0, "max": 12, "step": 0.1, "default": 6},
            {"id": "resistance", "label": "Resistance (Ω)", "min": 1, "max": 10000, "step": 1, "default": 100},
        ],
    },
}

REACTIONS = {
    "water": {"title": "Form water", "equation": ["H₂", "O₂", "H₂O"], "left_count": 2, "coefficients": [2, 1, 2], "atoms": {"H": [2, 0, 2], "O": [0, 2, 1]}},
    "ammonia": {"title": "Form ammonia", "equation": ["N₂", "H₂", "NH₃"], "left_count": 2, "coefficients": [1, 3, 2], "atoms": {"N": [2, 0, 1], "H": [0, 2, 3]}},
    "iron-oxide": {"title": "Form iron(III) oxide", "equation": ["Fe", "O₂", "Fe₂O₃"], "left_count": 2, "coefficients": [4, 3, 2], "atoms": {"Fe": [1, 0, 2], "O": [0, 2, 3]}},
    "methane": {"title": "Combust methane", "equation": ["CH₄", "O₂", "CO₂", "H₂O"], "left_count": 2, "coefficients": [1, 2, 1, 2], "atoms": {"C": [1, 0, 1, 0], "H": [4, 0, 0, 2], "O": [0, 2, 2, 1]}},
    "neutralization": {"title": "Neutralize hydrochloric acid with sodium hydroxide", "equation": ["NaOH", "HCl", "NaCl", "H₂O"], "left_count": 2, "coefficients": [1, 1, 1, 1], "atoms": {"Na": [1, 0, 1, 0], "O": [1, 0, 0, 1], "H": [1, 1, 0, 2], "Cl": [0, 1, 1, 0]}},
}

ELEMENTS = {
    1: "Hydrogen", 2: "Helium", 3: "Lithium", 4: "Beryllium", 5: "Boron",
    6: "Carbon", 7: "Nitrogen", 8: "Oxygen", 9: "Fluorine", 10: "Neon",
}


def _uid():
    return int(g.get("user_id") or 1)


def _error(message, status=400):
    return jsonify({"success": False, "error": message}), status


def _numeric(data, key, minimum, maximum):
    value = data.get(key)
    if isinstance(value, bool):
        raise ValueError(f"{key} must be a number.")
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a number.")
    if not math.isfinite(value) or value < minimum or value > maximum:
        raise ValueError(f"{key} must be between {minimum} and {maximum}.")
    return value


def _mark_completion(module, activity_id):
    now = datetime.now(timezone.utc).isoformat()
    connection = get_db()
    connection.execute(
        """
        INSERT INTO lab_completions (user_id, module, activity_id, completed_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id, module, activity_id) DO UPDATE SET completed_at = excluded.completed_at
        """,
        (_uid(), module, activity_id, now),
    )
    connection.commit()
    return now


@learning_labs_bp.get("/api/labs/catalog")
def lab_catalog():
    return jsonify({
        "success": True,
        "physics": [
            {"id": key, **{k: v for k, v in value.items() if k != "fields"}, "fields": value["fields"]}
            for key, value in PHYSICS.items()
        ],
        "chemistry": {
            "activities": [
                {"id": "atom-explorer", "title": "Atomic structure explorer", "description": "Explore proton, neutron, and electron counts for the first ten elements."},
                {"id": "reaction-balancer", "title": "Chemical equation balancer", "description": "Practise balancing safe, classroom-level example equations by conserving atoms."},
            ],
            "elements": [{"atomic_number": number, "name": name} for number, name in ELEMENTS.items()],
            "reactions": [
                {"id": key, "title": value["title"], "equation": value["equation"]}
                for key, value in REACTIONS.items()
            ],
        },
    })


@learning_labs_bp.post("/api/labs/physics/simulate")
def simulate_physics():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    simulation_id = data.get("simulation_id")
    simulation = PHYSICS.get(simulation_id)
    if not simulation:
        return _error("Choose a supported Physics simulation.")
    parameters = data.get("parameters")
    if not isinstance(parameters, dict):
        return _error("Send simulation parameters as an object.")
    try:
        values = {field["id"]: _numeric(parameters, field["id"], field["min"], field["max"]) for field in simulation["fields"]}
    except ValueError as error:
        return _error(str(error))

    if simulation_id == "motion":
        u, a, t = values["initial_velocity"], values["acceleration"], values["time"]
        results = {"final_velocity_m_s": u + a * t, "displacement_m": u * t + 0.5 * a * t * t}
        explanation = "Using the constant-acceleration model, final velocity is u + at and displacement is ut + ½at²."
    elif simulation_id == "force":
        results = {"acceleration_m_s2": values["net_force"] / values["mass"]}
        explanation = "Newton’s second law gives acceleration as net force divided by mass. The force sign indicates direction on the chosen axis."
    else:
        results = {"current_a": values["voltage"] / values["resistance"]}
        explanation = "For this ideal resistor model, Ohm’s law gives current as voltage divided by resistance. This is a conceptual simulation, not a wiring guide."
    return jsonify({"success": True, "simulation_id": simulation_id, "formula": simulation["formula"], "parameters": values, "results": results, "explanation": explanation})


@learning_labs_bp.post("/api/labs/chemistry/atom")
def inspect_atom():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    try:
        protons = _numeric(data, "protons", 1, 10)
        neutrons = _numeric(data, "neutrons", 0, 20)
        electrons = _numeric(data, "electrons", 0, 20)
    except ValueError as error:
        return _error(str(error))
    if any(not value.is_integer() for value in (protons, neutrons, electrons)):
        return _error("Proton, neutron, and electron counts must be whole numbers.")
    proton_count = int(protons)
    neutron_count = int(neutrons)
    electron_count = int(electrons)
    atomic_number = proton_count
    mass_number = proton_count + neutron_count
    charge = proton_count - electron_count
    completed_at = _mark_completion("chemistry", "atom-explorer")
    return jsonify({
        "success": True,
        "activity_id": "atom-explorer",
        "element": ELEMENTS[atomic_number],
        "atomic_number": atomic_number,
        "mass_number": mass_number,
        "charge": charge,
        "classification": "neutral atom" if charge == 0 else ("positive ion" if charge > 0 else "negative ion"),
        "explanation": "Atomic number equals proton count; mass number is protons plus neutrons; net charge compares protons and electrons.",
        "completed_at": completed_at,
    })


@learning_labs_bp.post("/api/labs/chemistry/balance")
def balance_reaction():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    reaction_id = data.get("reaction_id")
    reaction = REACTIONS.get(reaction_id)
    if not reaction:
        return _error("Choose a supported example reaction.")
    coefficients = data.get("coefficients")
    if not isinstance(coefficients, list) or len(coefficients) != len(reaction["coefficients"]):
        return _error("Enter one coefficient for each compound.")
    if any(isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > 100 for value in coefficients):
        return _error("Coefficients must be whole numbers from 1 to 100.")
    correct = coefficients == reaction["coefficients"]
    atoms = {}
    if correct:
        for element, counts in reaction["atoms"].items():
            split = reaction["left_count"]
            atoms[element] = {
                "left": sum(coefficient * count for coefficient, count in zip(coefficients[:split], counts[:split])),
                "right": sum(coefficient * count for coefficient, count in zip(coefficients[split:], counts[split:])),
            }
        completed_at = _mark_completion("chemistry", f"balance:{reaction_id}")
    else:
        completed_at = None
    return jsonify({
        "success": True,
        "correct": correct,
        "feedback": "Balanced correctly: each element has the same number of atoms on both sides." if correct else "Not balanced yet. Count each element on both sides, then adjust whole-number coefficients.",
        "atoms_per_side": atoms if correct else None,
        "completed_at": completed_at,
    })


@learning_labs_bp.post("/api/labs/completions")
def mark_lab_explored():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    module = data.get("module")
    activity_id = data.get("activity_id")
    valid = {
        "physics": set(PHYSICS),
        "chemistry": {"atom-explorer", "reaction-balancer"},
    }
    if module not in valid or activity_id not in valid[module]:
        return _error("Choose a valid learning activity.")
    completed_at = _mark_completion(module, activity_id)
    return jsonify({"success": True, "module": module, "activity_id": activity_id, "self_reported": True, "completed_at": completed_at})
