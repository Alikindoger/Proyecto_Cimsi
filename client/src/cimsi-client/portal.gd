extends Node2D

@export var next_world = ""

# Called when the node enters the scene tree for the first time.
func _ready() -> void:
	pass # Replace with function body.


# Called every frame. 'delta' is the elapsed time since the previous frame.
func _process(delta: float) -> void:
	pass

# Cuando tocamos el portal, le mandamos al server petición de cambiar servidor
func _on_area_2d_body_entered(body: Node2D) -> void:
	NetworkClient.change_world(next_world)
