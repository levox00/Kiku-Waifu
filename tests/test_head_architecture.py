import unittest
import numpy as np
from itertools import product
from PIL import Image
from packages.runtime.head_audit import _visible_material, affine_fit, interaction_response, screen, triangle_changes
from packages.runtime.pose import MeshPose, PoseEvaluator, PoseFrame
from test_schemas import fixture_documents


class HeadArchitectureTest(unittest.TestCase):
    def test_neck_surface_counts_visible_contribution_once(self):
        class Planes:
            size = (4,3)

            def posed_planes(self, pose, front_first):
                assert front_first
                face = Image.new("L", self.size, 255)
                if pose == "partial":
                    face.paste(0, (1,1,3,3))
                for ident,alpha in (("face",face),("neck-shadow",Image.new("L",self.size,128)),
                                    ("neck-base",Image.new("L",self.size,255))):
                    image = Image.new("RGBA",self.size)
                    image.putalpha(alpha)
                    yield ident,image

        model = Planes()
        group = {"neck-base","neck-shadow"}
        _, shown = _visible_material(model, "partial", group)
        self.assertEqual(shown["boundsXYXY"], [1,1,3,3])
        self.assertEqual(shown["visibleAlphaArea"], 4)
        self.assertEqual(shown["pixelsAbove8of255"], 4)
        _, hidden = _visible_material(model, "hidden", group)
        self.assertEqual(hidden["heightPx"], 0)
        self.assertIsNone(hidden["boundsXYXY"])
        self.assertIsNone(_visible_material(model, "partial", set())[1])

    def test_driver_loss_is_visible_per_drawable_despite_moving_siblings(self):
        def pose(lid, mouth, alpha):
            def mesh(x, opacity=1.):
                return MeshPose(np.array([[x,0.],[1+x,0.],[x,1.]]),opacity)
            return PoseFrame({}, {"lid":mesh(lid),"mouth":mesh(mouth),"iris":mesh(0,alpha)})
        frames=(pose(0,0,1),pose(1,2,.2),pose(4,5,1),pose(4,7,1))
        def coverage(ident, frame):
            return 0 if ident=="iris" and frame>=2 else 3.
        rows={r["mesh"]:r for r in interaction_response(*frames,coverage)}
        self.assertEqual(rows["mouth"]["status"],"MEASURED")
        self.assertEqual(rows["lid"]["status"],"LOST_DRIVER_RESPONSE")
        self.assertEqual(rows["lid"]["lostChannels"],["vertices"])
        self.assertEqual(rows["iris"]["status"],"SUBPIXEL_TURNED")
        self.assertEqual(rows["iris"]["lostChannels"],["opacity"])

    def test_flat_counterexamples_and_valid_roll(self):
        points=np.array([[0,0],[4,0],[0,2],[6,7]],dtype=float)
        for matrix in ([[0,-1],[1,0]],[[1,0],[0,.3]],[[.1,0],[0,1]],[[.8,.2],[.4,1]]):
            _,rms=affine_fit(points,points@matrix+[5,3])
            for axis in ("ParamAngleX","ParamAngleY"):
                self.assertIn("GLOBAL_AFFINE_ONLY",screen(axis,rms,10,False,0,[]))
        self.assertEqual(screen("ParamAngleZ",0,10,True,0,[]),[])
        self.assertIn("SHARED_PARENT_ONLY",screen("ParamAngleX",2,10,True,0,[]))
        folded=triangle_changes(points,points*[-1,1],[[0,1,2]])
        self.assertIn("FOLDED_OR_COLLAPSED_TRIANGLES",screen("ParamAngleX",2,10,False,3,[folded]))

    def test_angle_conditioned_lid_and_independent_driver(self):
        rig=fixture_documents()["RigIR"]
        rig["physicsGroups"]=[]
        rig["parameters"].extend(dict(id=p,minimum=0,maximum=1,default=0) for p in ("lid","gaze"))
        mesh=rig["meshes"][0]
        rest=np.array(mesh["vertices"],dtype=float)
        keys=[]
        for x,lid in product((-1,0,1),(0,1)):
            pts=rest.copy()
            pts[2,1]-=lid*(8+3*x)
            keys.append(dict(meshId=mesh["id"],coordinates={"head.x":x,"lid":lid},
                             positions=pts.tolist(),opacity=1-.5*lid*(1+x)/2))
        for v in (0,1):
            keys.append(dict(meshId=mesh["id"],coordinates={"gaze":v},positions=(rest+[v,0]).tolist()))
        rig["deformerKeyforms"]=[]
        rig["keyforms"]=keys
        evaluator=PoseEvaluator(rig)
        state=evaluator.evaluate({"head.x":.5,"lid":.5,"gaze":1}).meshes[mesh["id"]]
        self.assertAlmostEqual(state.vertices[2,1],rest[2,1]-4.75)
        self.assertAlmostEqual(state.opacity,.8125)
        self.assertAlmostEqual(state.vertices[2,0],rest[2,0]+1)
        rig["keyforms"].pop(0)
        with self.assertRaises(ValueError):
            PoseEvaluator(rig)
