class_name GameManager

extends Node2D

var player_scene : PackedScene = preload("res://player.tscn")

const MAP_SCENES : Dictionary = {
	"mapa1": "res://mapa1.tscn",
	"mapa2": "res://mapa2.tscn",
	"mundo_1": "res://mapa1.tscn",
}

@onready var player_container : Node2D = $"../Players"
@onready var map_container : Node2D = get_node_or_null("../MapContainer")

var my_player_id : String = ""
var my_player_node : Node2D = null
var is_connected : bool = false
var current_world : String = ""
var current_server_id : String = ""

var _hud_layer : CanvasLayer = null
var _hud_label : Label = null


func _ready() -> void:
	if NetworkClient.gameManager != null and NetworkClient.gameManager != self:
		queue_free()
		push_warning("Hay dos scripts de gameManager")
		return

	NetworkClient.gameManager = self
	_build_hud()
	if not NetworkClient.switching_server.is_connected(_on_switching_server):
		NetworkClient.switching_server.connect(_on_switching_server)
	if not NetworkClient.world_change_error.is_connected(_on_world_change_error):
		NetworkClient.world_change_error.connect(_on_world_change_error)


func _exit_tree() -> void:
	if NetworkClient.gameManager == self:
		NetworkClient.gameManager = null


func _build_hud() -> void:
	_hud_layer = CanvasLayer.new()
	_hud_layer.name = "MapHudLayer"
	add_child(_hud_layer)

	var panel := PanelContainer.new()
	panel.offset_left = 10.0
	panel.offset_top = 10.0
	_hud_layer.add_child(panel)

	var margin := MarginContainer.new()
	margin.add_theme_constant_override("margin_left", 8)
	margin.add_theme_constant_override("margin_right", 8)
	margin.add_theme_constant_override("margin_top", 4)
	margin.add_theme_constant_override("margin_bottom", 4)
	panel.add_child(margin)

	_hud_label = Label.new()
	_hud_label.text = "Desconectado"
	margin.add_child(_hud_label)


func _on_switching_server(target_world: String, target_server_id: String, _target_url: String) -> void:
	if _hud_label != null:
		_hud_label.text = "Cambiando a %s (%s)..." % [target_world, target_server_id]


func _on_world_change_error(_code: String, message: String) -> void:
	if _hud_label != null:
		_hud_label.text = "Mapa: %s | %s" % [current_world, message]


func _resolve_map_scene_path(world_name: String) -> String:
	var key := world_name.strip_edges().to_lower()
	if MAP_SCENES.has(key):
		return MAP_SCENES[key]
	var dynamic_path := "res://" + key + ".tscn"
	if ResourceLoader.exists(dynamic_path):
		return dynamic_path
	return MAP_SCENES["mapa1"]


func load_map(world_name: String, server_id: String = "") -> void:
	clear_map()
	current_world = world_name
	current_server_id = server_id

	var scene_path := _resolve_map_scene_path(world_name)
	var packed := load(scene_path) as PackedScene
	if packed != null:
		var map_instance := packed.instantiate()
		if map_container != null:
			map_container.add_child(map_instance)
		else:
			get_parent().add_child(map_instance)
			get_parent().move_child(map_instance, 0)
	else:
		push_warning("No se pudo cargar la escena del mapa: " + scene_path)

	if _hud_label != null:
		if server_id != "":
			_hud_label.text = "Mapa: %s | Sala: %s" % [world_name, server_id]
		else:
			_hud_label.text = "Mapa: %s" % world_name


func clear_map() -> void:
	if map_container == null:
		return
	for child in map_container.get_children():
		child.queue_free()


func _sanitize_id(raw_id: Variant) -> String:
	return str(raw_id).replace(".", "_").replace(":", "_").replace("/", "_")


func player_moved(message: Dictionary) -> void:
	var id := _sanitize_id(message.get("ID", ""))
	if id == "" or not player_container.has_node(id):
		return
	var player := player_container.get_node(id) as Node2D
	if player == null:
		return
	player.position.x = float(message.get("X", player.position.x))
	player.position.y = float(message.get("Y", player.position.y))


func add_player(data: Dictionary, is_local: bool = false) -> Node2D:
	var id := _sanitize_id(data.get("ID", ""))
	if id == "":
		return null

	if player_container.has_node(id):
		var existing := player_container.get_node(id) as Node2D
		if existing != null:
			existing.position = Vector2(float(data.get("X", 0.0)), float(data.get("Y", 0.0)))
		return existing

	var player_node := player_scene.instantiate() as Node2D
	player_node.name = id
	player_node.is_local = is_local
	player_node.position = Vector2(float(data.get("X", 0.0)), float(data.get("Y", 0.0)))
	player_container.add_child(player_node)

	if is_local:
		my_player_id = id
		my_player_node = player_node
		is_connected = true

	return player_node


func remove_player(raw_id: String) -> void:
	var id := _sanitize_id(raw_id)
	if id == "" or not player_container.has_node(id):
		return
	var node := player_container.get_node(id)
	if node == my_player_node:
		my_player_node = null
		is_connected = false
	node.queue_free()


func clear_players() -> void:
	if player_container == null:
		return
	for child in player_container.get_children():
		child.queue_free()
	my_player_node = null
	my_player_id = ""
	is_connected = false
