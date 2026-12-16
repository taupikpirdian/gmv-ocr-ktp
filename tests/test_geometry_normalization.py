import json

import cv2
import numpy as np
from PIL import Image
import pytest

from ktp_extractor.config import ExtractionConfig
from ktp_extractor.processors.image_processor import PreprocessConfig, preprocess


COLORS=[(255,0,0),(0,255,0),(0,0,255),(255,0,255)]


def card():
    image=np.full((800,1100,3),255,np.uint8)
    cv2.rectangle(image,(160,160),(920,640),(210,235,245),-1)
    cv2.rectangle(image,(160,160),(920,640),(20,20,20),3)
    for index,text in enumerate(['PROVINSI CONTOH','KOTA CONTOH','NIK: 0000000000000000',
                                'Nama: NAMA FIKTIF','Alamat: JL CONTOH','Kewarganegaraan: WNI']):
        cv2.putText(image,text,(220,250+index*45),cv2.FONT_HERSHEY_SIMPLEX,.75,(0,0,0),2)
    for point,color in zip([(190,200),(890,200),(890,600),(190,600)],COLORS):
        cv2.circle(image,point,10,color,-1)
    return image


def centers(image):
    output=[]
    for color in COLORS:
        y,x=np.where(np.all(np.abs(image.astype(np.int16)-np.array(color))<35,axis=2))
        assert len(x)>20, 'a source marker was lost'
        output.append((float(x.mean()),float(y.mean())))
    return output


@pytest.mark.parametrize('angle',[-12,7,18])
def test_skew_is_corrected_and_source_markers_preserved(angle):
    from ktp_extractor.processors.geometry_normalizer import normalize_document_geometry
    source=np.asarray(Image.fromarray(card()).rotate(angle,expand=True,fillcolor='white')).copy()
    before=source.copy()
    normalized,details=normalize_document_geometry(source)
    points=centers(normalized)
    assert details['method']=='deskew'
    assert abs(points[0][1]-points[1][1])<8
    assert abs(points[2][1]-points[3][1])<8
    assert np.array_equal(source,before)


def test_perspective_is_rectified_without_cropping_other_content():
    from ktp_extractor.processors.geometry_normalizer import normalize_document_geometry
    source=card()
    matrix=cv2.getPerspectiveTransform(np.float32([[160,160],[920,160],[920,640],[160,640]]),
        np.float32([[100,220],[910,110],[850,650],[180,700]]))
    source=cv2.warpPerspective(source,matrix,(1100,850),borderValue=(255,255,255))
    edge_colors=[(255,255,0),(0,255,255),(255,128,0),(128,0,255)]
    for point,color in zip([(15,15),(1080,15),(1080,830),(15,830)],edge_colors):cv2.circle(source,point,10,color,-1)
    normalized,details=normalize_document_geometry(source,perspective=True)
    assert details['method']=='perspective'
    points=centers(normalized)
    assert abs(points[0][1]-points[1][1])<10 and abs(points[2][1]-points[3][1])<10
    for color in edge_colors:
        assert np.sum(np.all(np.abs(normalized.astype(np.int16)-np.array(color))<35,axis=2))>20


@pytest.mark.parametrize('kind',['blank','aligned'])
def test_unchanged_images_are_not_resampled(kind):
    from ktp_extractor.processors.geometry_normalizer import normalize_document_geometry
    image=np.full((300,500,3),255,np.uint8) if kind=='blank' else card()
    normalized,details=normalize_document_geometry(image)
    assert details['method']=='unchanged' and np.array_equal(normalized,image)


def test_multiple_cards_are_not_reduced_to_one():
    from ktp_extractor.processors.geometry_normalizer import normalize_document_geometry
    image=np.full((1200,1100,3),255,np.uint8)
    small=cv2.resize(card(),(825,600))
    image[:600,100:925]=small;image[600:,100:925]=small
    normalized,details=normalize_document_geometry(image)
    assert details['method']!='perspective'
    for color in COLORS:
        mask=np.all(np.abs(normalized.astype(np.int16)-np.array(color))<35,axis=2).astype(np.uint8)
        count,_,stats,_=cv2.connectedComponentsWithStats(mask)
        assert sum(stats[i,cv2.CC_STAT_AREA]>20 for i in range(1,count))>=2


def test_preprocessing_normalizes_before_ocr_and_can_be_disabled():
    source=Image.fromarray(card()).rotate(7,expand=True,fillcolor='white')
    normalized,_=preprocess(source,1,PreprocessConfig())
    points=centers(normalized)
    assert abs(points[0][1]-points[1][1])<8
    original,_=preprocess(source,1,PreprocessConfig(deskew=False,perspective=False))
    assert np.array_equal(original,np.asarray(source))


def test_slight_tilt_is_not_resampled_by_default():
    from ktp_extractor.processors.geometry_normalizer import normalize_document_geometry
    image=np.asarray(Image.fromarray(card()).rotate(1.5,expand=True,fillcolor='white'))
    normalized,details=normalize_document_geometry(image)
    assert details['method']=='unchanged'
    assert np.array_equal(normalized,image)
    assert PreprocessConfig().perspective is False


def test_geometry_flags_are_validated_in_config(tmp_path):
    path=tmp_path/'config.json';path.write_text(json.dumps({'preprocessing':{'deskew':False,'perspective':False}}))
    config=ExtractionConfig.load(path)
    assert config.preprocessing.deskew is False and config.preprocessing.perspective is False
    path.write_text(json.dumps({'preprocessing':{'deskew':'yes'}}))
    with pytest.raises(ValueError,match='invalid_preprocessing_configuration'):ExtractionConfig.load(path)
