
bl_info = {
    "name": "Export WSO Object (.wso)",
    "author": "Mikael Sundberg (Pommes)",
    "version": (1, 0, 1),
    "blender": (2, 81, 0),
    "location": "File > Export > Scene to Workshop Object (.wso)",
    "description": "Export a Workshop Mesh",
    "wiki_url": "http://wiki.blender.org/index.php/Extensions:2.6/Py/"
                "Scripts/Import-Export/WSOMeshToScene",
    "category": "Import-Export",
}


"""
This script imports WSO Mesh into 3D Scenes (.wso)
"""

import pprint
import numpy as np
import bpy
import bmesh
import struct

from bpy.types import (MeshLoopColor)

from bpy.props import (
	StringProperty,
	CollectionProperty
	)
        
from bpy_extras.io_utils import (
	ExportHelper,
	)

class SceneToWSO(bpy.types.Operator, ExportHelper):
	""""""
	bl_idname = "export.wso_mesh_to_scene"
	bl_label = "Scene to WSO Mesh"
	bl_description = "Exports Scene to WSO Mesh"
	bl_options = {'REGISTER', 'UNDO'}
	
	#filename = StringProperty(name="File Name", description="Name of the file")
	#directory = StringProperty(name="Directory", description="Directory of the file")
	#filepath = bpy.props.StringProperty(subtype="FILE_PATH")

	filepath = bpy.props.StringProperty(subtype="FILE_PATH")
	directory: StringProperty()

	filename_ext = ".wso"
	filter_glob: StringProperty(default="*.wso", options={'HIDDEN'})

	files: CollectionProperty(
		name="File Path",
		type=bpy.types.OperatorFileListElement,
		)

	def execute(self, context):

		filepath = self.filepath
		
		fileVersion = 6
		pluginVersion = 1		
		
		wso = open(filepath, "wb");
		
		wso.write(struct.pack('i', fileVersion))
		
		# name
		pluginName = "blender wso plugin"
		wso.write(struct.pack('i', len(pluginName)))
		wso.write(pluginName.encode('utf-8'))
		wso.write(struct.pack('i', pluginVersion))

		for scn in bpy.data.scenes:

			mesh_owners = {}
			for ob in scn.objects:
				if ob.type == 'MESH':
					mesh_owners.setdefault(ob.data, []).append(ob)
					
			numMeshes = len(mesh_owners)
			wso.write(struct.pack('i', numMeshes))

			for mesh in bpy.data.meshes:
				
				if mesh in mesh_owners:
					
					ob = mesh_owners[mesh][0]
					bm = bmesh.new()
					bm.from_mesh(mesh)

					if mesh.is_editmode == True:
						self.report({'ERROR'}, 'Please exit edit mode before exporting')
						return {'CANCELLED'}

					# iterate uv layers
					diffuse_uv_layer = mesh.uv_layers[0]

					vertex_colors = np.empty(len(mesh.vertices), dtype=MeshLoopColor)
					#MeshLoopColor[len(mesh.vertices)]
					if(len(mesh.vertex_colors) > 0):
						for loop in mesh.loops:
							vertex_colors[loop.vertex_index] = mesh.vertex_colors[0].data[loop.vertex_index]

					wso.write(struct.pack('i', len(mesh.vertices)))
					for vi in range(0, len(mesh.vertices)):
						v = mesh.vertices[vi]
						wso.write(struct.pack('f', v.co[0])) 			# pos x
						wso.write(struct.pack('f', v.co[2])) 			# pos y
						wso.write(struct.pack('f', -v.co[1])) 			# pos z
						wso.write(struct.pack('i', v.index)) 			# vertex index					
						if(len(mesh.vertex_colors) > 0):
							wso.write(struct.pack('f', vertex_colors[vi].color[0]))		# tagval 1
							wso.write(struct.pack('f', vertex_colors[vi].color[1]))		# tagval 2
							wso.write(struct.pack('f', vertex_colors[vi].color[2]))		# tagval 3
							wso.write(struct.pack('f', vertex_colors[vi].color[3]))		# tagval 4
						else:
							wso.write(struct.pack('f', 0.0))
							wso.write(struct.pack('f', 0.0))
							wso.write(struct.pack('f', 0.0))
							wso.write(struct.pack('f', 0.0))
						weights = []
						groups = []
						for g in v.groups:
							groups.append(g.group)
							weights.append(g.weight)
						while len(groups) < 4:
							groups.append(-1)
							weights.append(0)
						for g in groups:
							print(f"Group: {g} Vertex {vi}")
							wso.write(struct.pack('i', g))							
						for w in weights:
							wso.write(struct.pack('f', w))
							
					wso.write(struct.pack('i', len(mesh.polygons)))
							
					extra_uv_layers = []
					for uv_l in mesh.uv_layers:
						if uv_l.name == "uv_0":
							diffuse_uv_layer = uv_l
						else:
							extra_uv_layers.append(uv_l)

					for fi in range(0, len(mesh.polygons)):
						f = mesh.polygons[fi]
						if len(f.vertices) > 3:
							self.report({'ERROR'}, 'Polygon contains more than 3 vertices, please triangulate mesh before exporting to WSO')
							return {'CANCELLED'}
						for vi, loop, i in zip(f.vertices, f.loop_indices, range(3)):							
							v = mesh.vertices[vi]
							wso.write(struct.pack('H', vi))						# vert index
							wso.write(struct.pack('f', v.normal[0]))				# normal x
							wso.write(struct.pack('f', v.normal[2]))				# normal y
							wso.write(struct.pack('f', -v.normal[1]))				# normal z
							wso.write(struct.pack('f', diffuse_uv_layer.data[loop].uv[0]))		# uv x
							wso.write(struct.pack('f', 1 - diffuse_uv_layer.data[loop].uv[1]))	# uv y
							wso.write(struct.pack('i', len(extra_uv_layers)))			# extra uv y
							for e_uv in extra_uv_layers:
								wso.write(struct.pack('f', e_uv.data[loop].uv[0]))		# uv x
							wso.write(struct.pack('i', len(extra_uv_layers)))			# extra uv x
							for e_uv in extra_uv_layers:
								wso.write(struct.pack('f', 1 - e_uv.data[loop].uv[1]))		# uv x
					wso.write(struct.pack('i', 0))					# geostates
					wso.write(struct.pack('i', len(mesh.name)))
					wso.write(mesh.name.encode('utf-8'))
					wso.write(struct.pack('i', len(ob.vertex_groups)))		# bones used in this part
					for g in ob.vertex_groups:
						wso.write(struct.pack('i', len(g.name)))
						wso.write(g.name.encode('utf-8'))

			wso.write(struct.pack('i', 0))							# bones in whole model
			print("DONE")

		return {'FINISHED'}
					
	def invoke(self, context, event):
		context.window_manager.fileselect_add(self)
		return {'RUNNING_MODAL'}

# Registering / Unregister
def menu_func(self, context):
    self.layout.operator(SceneToWSO.bl_idname, text="Scene to WSO Mesh (.wso)", icon='PLUGIN')

def register():
    bpy.utils.register_class(SceneToWSO)
    bpy.types.TOPBAR_MT_file_export.append(menu_func)

def unregister():
    bpy.utils.unregister_class(SceneToWSO)
    bpy.types.TOPBAR_MT_file_export.remove(menu_func)

if __name__ == "__main__":
    register()
