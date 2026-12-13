import cv2

def draw_debug_rectangle( image_path, areas, out_path = None ):
  img = cv2.imread(image_path)
  if img is None:
    raise ValueError(f"Could not load image at {image_path}")

  if isinstance(areas, dict):
    areas = [areas]

  color = (0, 0, 255)
  thickness = 2

  for area in areas:
    if 'left' in area and 'top' in area and 'width' in area and 'height' in area:
      start_point = ( int(area['left']), int(area['top']) )
      end_point = ( 
        start_point[0] + int(area['width']), 
        start_point[1] + int(area['height']) 
      )
      img = cv2.rectangle(img, start_point, end_point, color, thickness)

      if 'center' in area and 'x' in area['center'] and 'y' in area['center']:
        center_coordinates = ( int(area['center']['x']), int(area['center']['y']) )
        img = cv2.circle(img, center_coordinates, thickness, color, -1)
    elif 'x' in area and 'y' in area:
      center_coordinates = ( int(area['x']), int(area['y']) )
      img = cv2.circle(img, center_coordinates, thickness, color, -1)
    else:
      raise ValueError(f"Unsupported area format for drawing: {area}")

  if not out_path:
    out_path = image_path
  cv2.imwrite( out_path, img)
