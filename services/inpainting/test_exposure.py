import unittest

import numpy as np

from hair_exposure import backing_request,exclusive_fragment_claims,exposed_hair,moving_reveal,ordered_backings


class HairExposureTests(unittest.TestCase):
    def test_moving_completion_is_pulled_back_beneath_the_opaque_overlap(self):
        moving = np.zeros((90,100),np.uint8)
        moving[8:80,42:66] = 255
        cover = np.zeros_like(moving)
        cover[:86,:42] = 255
        cover[64:80,36] = 128
        prediction = np.full_like(moving,255)
        uncertain = np.zeros_like(moving,bool)
        pivot = (45,8)
        _, outward = moving_reveal(moving,cover,prediction,uncertain,[12],pivot)
        _, inward = moving_reveal(moving,cover,prediction,uncertain,[-12],pivot)
        self.assertTrue(outward[65,39])
        self.assertFalse(inward[65,39])
        self.assertFalse(outward[:,36][64:80].any())
        self.assertFalse(outward[moving>0].any())
        _,neutral = moving_reveal(moving,cover,prediction,uncertain,[0],pivot)
        self.assertFalse(neutral.any())

    def test_siblings_sharing_one_prediction_keep_their_overlap_unassigned(self):
        a = np.array([[True,True,False]])
        b = np.array([[False,True,True]])
        for supports in ({"a":a,"b":b}, {"b":b,"a":a}):
            unique, disputed = exclusive_fragment_claims(supports)
            np.testing.assert_array_equal(disputed, [[False,True,False]])
            np.testing.assert_array_equal(unique["a"], [[True,False,False]])
            np.testing.assert_array_equal(unique["b"], [[False,False,True]])

    def test_only_one_observed_junction_resolves_shared_material(self):
        a = np.array([[True,True,False]])
        b = np.array([[False,True,True]])
        for order,front in (({"a":"b"},"a"),({"b":"a"},"b")):
            unique,disputed = exclusive_fragment_claims({"a":a,"b":b},order)
            self.assertFalse(disputed.any())
            self.assertTrue(unique[front][0,1])
            self.assertFalse((unique["a"] & unique["b"]).any())
        for supports,order in (({"a":a,"b":b},{"a":"b","b":"a"}),
                               ({"a":a,"b":b,"c":a},{"a":"b"})):
            _,disputed = exclusive_fragment_claims(supports,order)
            self.assertTrue(disputed[0,1])

    def test_occluded_materials_use_frontmost_supported_receiver_and_keep_unseen_area_open(self):
        front = np.zeros((12,17),np.uint8)
        front[2:10,5:14] = 255
        rear = np.zeros_like(front,bool)
        rear[2:10,4] = True
        cheek = np.zeros_like(front,bool)
        cheek[2:10,14] = True
        rear_prediction = np.zeros_like(front)
        rear_prediction[2:9,4:15] = 255
        cheek_prediction = np.zeros_like(front)
        cheek_prediction[2:7,9:15] = 255
        exposed = front>0
        supports = [("rear",rear,rear_prediction),("cheek",cheek,cheek_prediction)]
        result = ordered_backings(exposed,front,supports,np.zeros_like(exposed))
        self.assertTrue(result["cheek"][5,11] and result["rear"][5,6])
        self.assertFalse((result["rear"] & result["cheek"]).any())
        self.assertFalse((result["rear"] | result["cheek"])[9,10])

    def test_only_connected_fully_occluded_pixels_enter_the_repair(self):
        front = np.zeros((48,70),np.uint8)
        front[10:40,18:28] = 255
        front[10:40,49:60] = 255
        front[10:40,18] = 150
        receiver = np.zeros_like(front,bool)
        receiver[8:42,5:14] = True
        unknown = np.zeros_like(receiver)
        unknown[14:25,14:18] = True
        prediction = np.full_like(front,255)
        prediction[35:40,:] = 50
        exposed = front>0
        selected = backing_request(exposed,front,receiver,prediction,unknown)
        self.assertTrue(selected[18,20])
        self.assertFalse(selected[:,49:].any())
        self.assertFalse(selected[:,18].any())
        self.assertFalse(selected[35:].any())
        self.assertFalse((selected & unknown).any())
        self.assertFalse(backing_request(exposed,front,receiver,prediction,np.zeros_like(unknown)).any())

    def test_swing_keeps_pivot_and_does_not_inpaint_source_edge(self):
        front = np.zeros((77,59),np.uint8)
        front[7:70,20:33] = 255
        front[:,20] = np.where(front[:,20]>0,188,0)
        exposed,pivot = exposed_hair(front,[-8,0,8])
        self.assertGreater(exposed[55:].sum(),exposed[:20].sum())
        self.assertGreaterEqual(pivot[0],20)
        self.assertLess(pivot[1],15)
        self.assertFalse(exposed[:,20].any())
        self.assertFalse(exposed_hair(front,[0])[0].any())
