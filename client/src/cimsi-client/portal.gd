extends Node2D

@export var next_world : String = ""
@export var label_text : String = ""

var _triggered : bool = false


func _ready() -> void:
	var lbl := get_node_or_null("Label") as Label
	if lbl != null:
		if label_text != "":
			lbl.text = label_text
		elif next_world != "":
			lbl.text = "-> " + next_world
		else:
			lbl.text = "Portal"

	if not NetworkClient.world_change_error.is_connected(_on_world_change_error):
		NetworkClient.world_change_error.connect(_on_world_change_error)


func _on_world_change_error(_code: String, _message: String) -> void:
	_triggered = false


# Cuando el jugador local toca el portal, pedimos al servidor cambiar al mapa destino
func _on_area_2d_body_entered(body: Node2D) -> void:
	if body.get("is_local") != true:
		return
	if _triggered or NetworkClient.is_switching:
		return
	var target := next_world.strip_edges()
	if target == "":
		return

	_triggered = true
	print("[Portal] Solicitando cambio de mapa hacia: " + target)
	NetworkClient.change_world(target)


func _on_area_2d_body_exited(body: Node2D) -> void:
	if body.get("is_local") == true:
		_triggered = false
