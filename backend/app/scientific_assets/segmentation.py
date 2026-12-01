"""Bounded, deterministic visible-color segmentation. No learned masks or inferred anatomy."""
import hashlib,io,json
import cv2
import numpy as np
from PIL import Image,ImageOps
from scipy.ndimage import binary_fill_holes
from .registry import ROOT
from .anatomy import recognized_context

VERSION='visible-mask-extrusion-1'

def contour(mask):
    contours,_=cv2.findContours(mask.astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    if not contours:return None
    largest=max(contours,key=cv2.contourArea)
    approximation=cv2.approxPolyDP(largest,max(1.,cv2.arcLength(largest,True)*.003),True).reshape(-1,2)
    if not 3<=len(approximation)<=128 or cv2.contourArea(approximation)<120:return None
    return approximation.tolist()

def segment(data,spec):
    with Image.open(io.BytesIO(data)) as source:
        image=ImageOps.exif_transpose(source).convert('RGB');image.thumbnail((768,768));rgb=np.asarray(image)
    h,w=rgb.shape[:2];hsv=cv2.cvtColor(rgb,cv2.COLOR_RGB2HSV)
    # Purple annotation leaders, black text, pale watermarks and white page are
    # not anatomical foreground. Never use Gemini's display coordinates as pixels.
    red=((hsv[:,:,0]<14)|(hsv[:,:,0]>170))&(hsv[:,:,1]>65)&(hsv[:,:,2]>45)
    saturated=(hsv[:,:,1]>70)&(hsv[:,:,2]>55)
    organ=recognized_context(spec).organ;mask=red if organ=='lung' else saturated
    mask=cv2.morphologyEx(mask.astype(np.uint8),cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
    n,labels,stats,_=cv2.connectedComponentsWithStats(mask)
    candidates=[i for i in range(1,n) if stats[i,cv2.CC_STAT_AREA]>.025*w*h and stats[i,cv2.CC_STAT_WIDTH]>.08*w and stats[i,cv2.CC_STAT_HEIGHT]>.15*h and stats[i,cv2.CC_STAT_LEFT]>.03*w and stats[i,cv2.CC_STAT_TOP]>.03*h]
    result={'version':VERSION,'method':'OpenCV HSV foreground + connected components + morphology + external contours','width':w,'height':h,'status':'segmentation_failed','regions':[],'limitation':'No reliable large colored anatomical region was isolated. Text/leader lines and grayscale or overlapping structures were not guessed.'}
    if not candidates:return result
    regions=[]
    if organ=='lung':
        main=max(candidates,key=lambda i:stats[i,cv2.CC_STAT_AREA]);whole=binary_fill_holes(labels==main);ys,xs=np.where(whole);x0,x1,y0,y1=xs.min(),xs.max(),ys.min(),ys.max();mid=int(np.median(xs[(ys<y0+(y1-y0)*.35)]));span=x1-x0
        yy,xx=np.mgrid[:h,:w];band=max(5,int(span*.07));below=y0+(y1-y0)*.24
        for id,selection in [('image_left_lung',(xx<mid-band)&(yy>below)),('image_right_lung',(xx>mid+band)&(yy>below))]:
            part=whole&selection
            if part.sum()<.08*whole.sum():return result
            regions.append((id,part))
        # A narrow central airway is only retained where it is actually visible.
        trachea=whole&(abs(xx-mid)<=band)&(yy>y0+(y1-y0)*.11)&(yy<y0+(y1-y0)*.51)
        if trachea.sum()>100:regions.append(('visible_trachea',trachea))
        # Bright pink airway pixels seeded near the carina. Fine branches that
        # cannot be separated from lung shading are explicitly not reconstructed.
        pale=whole&(rgb[:,:,0]>190)&(hsv[:,:,1]<145)&(yy>y0+(y1-y0)*.49)&(yy<y0+(y1-y0)*.76)&(abs(xx-mid)<span*.35)
        count,l,st,_=cv2.connectedComponentsWithStats(pale.astype(np.uint8))
        selected=[i for i in range(1,count) if st[i,cv2.CC_STAT_AREA]>80 and st[i,cv2.CC_STAT_TOP]<y0+(y1-y0)*.60]
        if selected:
            airway=np.isin(l,selected);regions.append(('visible_bronchi',airway))
        result['limitation']='Only visible silhouettes and separable airway pixels are raised. Fine bronchioles, alveoli inset, hidden anatomy and anatomical depth are not reconstructed.'
    else:
        for index,id in enumerate(sorted(candidates,key=lambda i:-stats[i,cv2.CC_STAT_AREA])[:8]):regions.append((f'visible_region_{index+1}',binary_fill_holes(labels==id)))
    review_path=ROOT/'public/scientific/segmentation-reviews.json';reviews=json.loads(review_path.read_text(encoding='utf-8')) if review_path.is_file() else {}
    review=reviews.get(hashlib.sha256(data).hexdigest(),{})
    for id,mask in regions:
        points=contour(mask)
        if points is None:continue
        semantic=review.get('regions',{}).get(id,{})
        component=next((c for c in spec.components if c.label.casefold()==semantic.get('label','').casefold()),None)
        result['regions'].append({'id':id,'label':semantic.get('display_label',id.replace('_',' ').title()),'component_id':component.id if component else None,'mapping_status':'reviewed_visible_annotation' if semantic else 'unassigned_mask_requires_review','contour':points,'pixel_area':int(mask.sum()),'depth':.14 if 'lung' in id else .20,'color':'#'+''.join(f'{int(v):02x}' for v in rgb[mask].mean(axis=0)),'explanation':'Extruded visible image pixels; back and side surfaces are illustrative geometry, not hidden anatomy.'})
    if result['regions']:
        result['status']='contours_validated';result['validation']={'region_count':len(result['regions']),'all_contours_nonzero_area':True,'max_points':max(len(r['contour']) for r in result['regions']),'semantic_review':bool(review),'excluded':'small components, low-saturation backgrounds, purple labels/leaders, black text and detached inset'}
    return result
