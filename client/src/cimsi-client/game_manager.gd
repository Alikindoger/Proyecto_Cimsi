class_name GameManager

extends Node2D

# Escena en la que se introducen los personajes
var player_scene : PackedScene = preload("res://player.tscn")

# Contenedor donde se crean los jugadores
@onready var player_container = $"../Players"

# Variables sobre el jugador que se crea
var my_player_id : String
var my_player_node 
var is_connected : bool = false

func _ready() -> void:
	# Comprueba la conexión con el gameManager
	if NetworkClient.gameManager != null:
		queue_free()
		push_warning("Hay dos scripts de gameManager")
	
	NetworkClient.gameManager = self

func player_moved(message):
	var id = str(message.get("ID")).replace(".","_")
	var player = player_container.get_node(id)
	player.position.x = int(message.get("X"))
	player.position.y = int(message.get("Y"))

# Función que crea un jugador y lo añade al contenedor de jugadores
func add_player(data, is_local = false):
	my_player_node = player_scene.instantiate()
	my_player_node.name = str(data.get("ID"))# el nodo del jugador con su ID
	my_player_node.is_local = is_local
	my_player_node.position = Vector2(data.get("X"),data.get("Y"))
	player_container.add_child(my_player_node)
