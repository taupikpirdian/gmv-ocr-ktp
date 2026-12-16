"""Conservative pixel geometry normalization; retain the entire source frame."""
from math import atan2, degrees

import cv2
import numpy as np


def _order_corners(points):
    points=np.asarray(points,dtype=np.float32).reshape(4,2)
    center=points.mean(axis=0)
    order=np.argsort(np.arctan2(points[:,1]-center[1],points[:,0]-center[0]))
    points=points[order]
    return np.roll(points,-int(np.argmin(points.sum(axis=1))),axis=0)


def _card_boundaries(image):
    height,width=image.shape[:2]
    scale=min(1.,1200/max(height,width))
    small=cv2.resize(image,None,fx=scale,fy=scale) if scale<1 else image
    gray=cv2.cvtColor(small,cv2.COLOR_RGB2GRAY)
    edges=cv2.Canny(cv2.GaussianBlur(gray,(5,5),0),45,130)
    closed=cv2.morphologyEx(edges,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    contours,_=cv2.findContours(closed,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    candidates=[];area=gray.shape[0]*gray.shape[1]
    for contour in sorted(contours,key=cv2.contourArea,reverse=True)[:50]:
        if not .08*area<cv2.contourArea(contour)<.97*area:
            continue
        polygon=cv2.approxPolyDP(contour,.02*cv2.arcLength(contour,True),True)
        if len(polygon)!=4 or not cv2.isContourConvex(polygon):
            continue
        corners=_order_corners(polygon)
        sides=np.linalg.norm(corners-np.roll(corners,-1,axis=0),axis=1)
        if min(sides)<=0 or not 1.3<(sides[0]+sides[2])/(sides[1]+sides[3])<2.05:
            continue
        top=corners[1]-corners[0]
        if abs(degrees(atan2(top[1],top[0])))>25:
            continue
        # The inside/outside of one printed border produces duplicate contours.
        if any(cv2.intersectConvexConvex(corners,other)[0] >
               .8*min(cv2.contourArea(corners),cv2.contourArea(other)) for other in candidates):
            continue
        candidates.append(corners)
    return [points/scale for points in candidates],edges


def _dominant_angle(edges):
    height,width=edges.shape
    lines=cv2.HoughLinesP(edges,1,np.pi/720,threshold=45,
        minLineLength=max(25,width*.07),maxLineGap=8)
    if lines is None:
        return None
    segments=[]
    for x1,y1,x2,y2 in lines[:,0,:]:
        if x2<x1:x1,y1,x2,y2=x2,y2,x1,y1
        angle=degrees(atan2(y2-y1,x2-x1))
        if abs(angle)<=25:
            segments.append((angle,float(np.hypot(x2-x1,y2-y1)),(y1+y2)/2))
    if len(segments)<4:
        return None
    histogram={}
    for angle,length,_ in segments:
        bucket=round(angle*2)/2
        histogram[bucket]=histogram.get(bucket,0)+length
    peak=max(histogram,key=histogram.get)
    cluster=[segment for segment in segments if abs(segment[0]-peak)<=1.25]
    if (len(cluster)<4 or sum(s[1] for s in cluster)<.65*sum(s[1] for s in segments)
            or max(s[2] for s in cluster)-min(s[2] for s in cluster)<.15*height):
        return None
    return sum(angle*length for angle,length,_ in cluster)/sum(s[1] for s in cluster)


def _warp_complete_frame(image, matrix):
    height,width=image.shape[:2]
    corners=np.float32([[0,0],[width-1,0],[width-1,height-1],[0,height-1]])
    denominator=np.c_[corners,np.ones(4)]@matrix[2]
    if not np.all(np.isfinite(denominator)) or min(denominator)<=.15:
        return None
    transformed=cv2.perspectiveTransform(corners[None],matrix)[0]
    low=np.floor(transformed.min(axis=0))-2
    high=np.ceil(transformed.max(axis=0))+2
    size=high-low+1
    # Reject a near-horizon homography instead of allocating an enormous canvas.
    if (not np.all(np.isfinite(size)) or min(size)<=0 or np.prod(size)>3*width*height
            or max(size)>2.1*max(width,height)):
        return None
    translation=np.array([[1,0,-low[0]],[0,1,-low[1]],[0,0,1]],dtype=np.float64)
    return cv2.warpPerspective(image,translation@matrix,tuple(size.astype(int)),
        flags=cv2.INTER_CUBIC,borderValue=(255,255,255))


def normalize_document_geometry(image: np.ndarray, *, deskew: bool = True,
                                perspective: bool = False) -> tuple[np.ndarray,dict]:
    """Return RGB pixels and safe diagnostics; do not crop, invent text or run OCR."""
    details={'method':'unchanged','angle_degrees':0.,'detected_cards':0}
    if not (deskew or perspective) or min(image.shape[:2])<32:
        return image,details
    candidates,edges=_card_boundaries(image)
    details['detected_cards']=len(candidates)
    angle=_dominant_angle(edges) if deskew else None
    if len(candidates)==1:
        corners=candidates[0]
        sides=np.linalg.norm(corners-np.roll(corners,-1,axis=0),axis=1)
        top=corners[1]-corners[0];bottom=corners[2]-corners[3]
        top_angle=degrees(atan2(top[1],top[0]));bottom_angle=degrees(atan2(bottom[1],bottom[0]))
        distorted=(abs(sides[0]-sides[2])/max(sides[0],sides[2])>.04 or
                   abs(sides[1]-sides[3])/max(sides[1],sides[3])>.04 or abs(top_angle-bottom_angle)>2)
        if perspective and distorted:
            width=(sides[0]+sides[2])/2;height=(sides[1]+sides[3])/2
            target=np.float32([[0,0],[width,0],[width,height],[0,height]])
            result=_warp_complete_frame(image,cv2.getPerspectiveTransform(corners,target))
            if result is not None:
                return result,{**details,'method':'perspective','angle_degrees':round((top_angle+bottom_angle)/2,3)}
        elif deskew and not distorted:
            angle=(top_angle+bottom_angle)/2
    # Vision already tolerates slight tilt. Avoid resampling small angles: native
    # OCR comparisons showed identity regressions below three degrees.
    if deskew and angle is not None and 3<=abs(angle)<=25:
        height,width=image.shape[:2]
        rotation=cv2.getRotationMatrix2D((width/2,height/2),angle,1.)
        result=_warp_complete_frame(image,np.vstack([rotation,[0,0,1]]))
        if result is not None:
            return result,{**details,'method':'deskew','angle_degrees':round(angle,3)}
    return image,details
